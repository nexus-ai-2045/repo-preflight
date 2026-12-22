#!/usr/bin/env python3
"""名義・本文の必須検査（道具の痕跡は止めない。共著者行は名簿・道具の noreply のメールだけ通す）。

個人の型はこのファイルに書かない。非公開の設定から読む:
  1. 環境変数 PREFLIGHT_PRIVATE_PATTERNS_FILE が指すJSON
  2. 環境変数 PREFLIGHT_PRIVATE_PATTERNS（JSON文字列。CIのシークレット用）
設定が無いときは「設定なし」で失敗する（任意にしない）。
"""

from __future__ import annotations
import functools, hashlib, html, json, os, re, shutil, subprocess, sys, tempfile, unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote
import importlib.util
import io
import tokenize

# path文法の正本（identity_normalization.py）を同梱fileから読む。別の文法を持たない。
_PATH_SPEC = importlib.util.spec_from_file_location(
    "_identity_gate_path_grammar",
    Path(__file__).resolve().with_name("identity_normalization.py"),
)
_PATH_GRAMMAR = importlib.util.module_from_spec(_PATH_SPEC)
_PATH_SPEC.loader.exec_module(_PATH_GRAMMAR)

# 行境界は LF のみ。\s は制御文字を吸収し、検査前に攻撃値を消してしまう。
TRAILER_RE = re.compile(
    r"^[ \t]*(co-authored-by|signed-off-by)[ \t]*:([^\n]*)$", re.I | re.M
)
# 公開の入口では「〜-by:」の署名行をすべて見る（Assisted-by・Reviewed-by など。敵対的レビュー M6）
PUBLIC_TRAILER_RE = re.compile(
    r"^[ \t]*([a-z][a-z0-9]*(?:-[a-z0-9]+)*-by)[ \t]*:([^\n]*)$", re.I | re.M
)
# 公開してよい汎用の型（個人名は入れない）
USER_DIRECTORY_COMPONENT = "Users"
LINUX_DIRECTORY_COMPONENT = "home"
GENERIC_PATH_RES = [
    re.compile(r"[A-Za-z]:[/\\]Us" r"ers[/\\][^/\\\s]+"),
    re.compile(rf"/{USER_DIRECTORY_COMPONENT}/[^/\s]+"),
    re.compile(rf"/{LINUX_DIRECTORY_COMPONENT}/[^/\s]+"),
    re.compile(r"~[A-Za-z0-9_.-]+/"),  # ホームの省略記法
]
# 伏せた書き方（[at]・(dot) など）と、文字列の連結（"…" + "…"）
_AT_FORM_RE = re.compile(r"\s*[\[({<]\s*at\s*[\])}>]\s*", re.I)
# レビュー3C 中以下: 括弧で囲んだ点（[.]・(.)・{.}）も伏せた点として戻す
_DOT_FORM_RE = re.compile(r"\s*[\[({<]\s*(?:dot|[.])\s*[\])}>]\s*", re.I)
# レビュー3C 中以下: + の無い隣り合う文字列（"…" "…"）も連結として見る
_CONCAT_RE = re.compile(r"[\"']\s*\+?\s*[\"']")
_JSON_ESCAPE_RE = re.compile(r"\\u([0-9a-fA-F]{4})")
# レビュー3C 中以下: 言語の文字列エスケープ（\x2f・8進の \057）
_BYTE_ESCAPE_RE = re.compile(r"\\(?:x([0-9a-fA-F]{2})|([0-7]{3}))")
# レビュー3C 中以下: ゼロ幅の文字と、ハイフンに似た文字
_ZERO_WIDTH_RE = re.compile("[\u00ad\u200b-\u200f\u2060\ufeff]")
_HYPHEN_LIKE = str.maketrans(
    {c: "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"}
)


def text_variants(text: str) -> list[str]:
    """検査に使う写し（元の値・URL を何重にでも戻した値・JSON の \\u・HTML 実体・NFKC・伏せ字・連結）。

    判定のためだけに作り、外へは出さない。敵対的レビュー H1〜H3。
    変わり得ない写しは作らない（`%` が無ければ URL を戻さない、ASCII だけなら NFKC を掛けない など）。
    同じ本文の写しは直近のものを使い回す（形の判定とメールの判定で二度作らない）。
    """
    return list(_text_variants(text))


def _join_literal_boundaries(text: str) -> str:
    # bytes の外側の引用と、その中に書かれた式の引用は別の層。
    # 一方の層を消して、値をソースの属性名につなげてはいけない。
    protected = set()
    offset = 0
    # 追加行を集めた差分は、ファイル全体としては構文が閉じないことがある。
    # 各行で確定できる bytes リテラルだけを取り扱う。
    for line in text.splitlines(keepends=True):
        if re.search(r"\b(?:br?|rb)[\"']", line, re.I):
            try:
                for token in tokenize.generate_tokens(io.StringIO(line).readline):
                    prefix = re.match(r"(?i)(?:br?|rb)([\"'])", token.string)
                    if token.type != tokenize.STRING or prefix is None:
                        continue
                    outer_open = token.start[1] + prefix.end() - 1
                    outer_close = token.end[1] - 1
                    if (
                        line[outer_open + 1] in ("'", '"')
                        and line[outer_open + 1] != line[outer_open]
                    ):
                        protected.add(offset + outer_open)
                    if (
                        line[outer_close - 1] in ("'", '"')
                        and line[outer_close - 1] != line[outer_close]
                    ):
                        protected.add(offset + outer_close)
            except (tokenize.TokenError, SyntaxError, ValueError):
                # 未完の行でも、取得済みの境界は保持する。
                pass
        offset += len(line)
    return _CONCAT_RE.sub(
        lambda match: (
            match.group()
            if match.start() in protected or match.end() - 1 in protected
            else ""
        ),
        text,
    )


@functools.lru_cache(maxsize=4)
def _text_variants(text: str) -> tuple[str, ...]:
    out = [text]
    current = text
    for _ in range(4):
        if "%" not in current:
            break
        decoded = unquote(current)
        if decoded == current:
            break
        out.append(decoded)
        current = decoded
    for value in list(out):
        if "\\" not in value and "&" not in value:
            continue
        unescaped = _JSON_ESCAPE_RE.sub(lambda m: chr(int(m.group(1), 16)), value)
        unescaped = _BYTE_ESCAPE_RE.sub(
            lambda m: chr(int(m.group(1), 16) if m.group(1) else int(m.group(2), 8)),
            unescaped,
        )
        unescaped = html.unescape(unescaped.replace("\\/", "/"))
        if unescaped != value:
            out.append(unescaped)
            if "%" in unescaped:
                again = unquote(unescaped)
                if again != unescaped:
                    out.append(again)
    for value in list(out):
        if value.isascii():
            normal = value
        else:
            normal = _ZERO_WIDTH_RE.sub("", value).translate(_HYPHEN_LIKE)
            normal = unicodedata.normalize("NFKC", normal)
        normal = _DOT_FORM_RE.sub(".", _AT_FORM_RE.sub("@", normal))
        if '"' in normal or "'" in normal:
            normal = _join_literal_boundaries(normal)
        out.append(normal)
    return tuple(dict.fromkeys(out))


# 誰のものかに関係なく、形だけで止めるもの（非公開の照合値は要らない）。
# 個人のメールドメイン。会社・組織のドメインや noreply は対象外。
PERSONAL_MAIL_DOMAINS = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "yahoo.com",
        "yahoo.co.jp",
        "ymail.com",
        "outlook.com",
        "outlook.jp",
        "hotmail.com",
        "hotmail.co.jp",
        "live.com",
        "live.jp",
        "msn.com",
        "icloud.com",
        "me.com",
        "mac.com",
        "aol.com",
        "proton.me",
        "protonmail.com",
        "gmx.com",
        "gmx.net",
        "docomo.ne.jp",
        "ezweb.ne.jp",
        "au.com",
        "softbank.ne.jp",
        "i.softbank.jp",
        "nifty.com",
    }
)
# 国や地域で末尾が変わる個人向けの大手（gmail.co.uk・yahoo.de など）と、短い個人向けドメイン
PERSONAL_MAIL_FAMILY_RE = re.compile(
    r"^(?:gmail|googlemail|yahoo|ymail|rocketmail|outlook|hotmail|live|msn|icloud|me|mac|aol|"
    r"proton|protonmail|pm|gmx|web|yandex|mail|inbox|qq|foxmail|163|126|yeah|sina|sohu|naver|"
    r"hanmail|daum|fastmail|tutanota|tuta|tutamail|zoho|zohomail|hey|duck|mailbox|posteo|"
    r"libero|orange|free|laposte|t-online|seznam|wp|o2|rediffmail|rambler|ezweb|docomo|"
    r"softbank|nifty|biglobe|ocn|so-net|excite|livedoor)"
    r"[.](?:com|net|org|me|ne|co|or|jp|uk|de|fr|it|es|ru|cn|kr|in|br|ca|au|nl|be|ch|at|pl|cz|"
    r"se|no|dk|fi|ie|nz|mx|ar|tw|hk|sg|io|ai|info|biz|eu)(?:[.][a-z]{2})?$",
    re.I,
)


def personal_mail_domain(domain: str) -> bool:
    domain = domain.casefold().rstrip(".")
    return domain in PERSONAL_MAIL_DOMAINS or bool(
        PERSONAL_MAIL_FAMILY_RE.match(domain)
    )


# レビュー3C 高5: ドメインの末尾は英字2文字以上（@v4.1.0・lodash@4.17.21・x@W.T を外す）。
# Punycode の末尾（xn--…）は英字でなくてもメールとして見る。
# 画像の倍率（ファイル名の後の「@2x.png」）は、倍率の直後が画像の拡張子で終わるとき
# （拡張子の後ろが末尾か境界）だけメールとして見ない。「@2x.png.」の後にドメインが続く形は見る。
# （2x.company.com のような本物のドメインは見る）。
MAIL_RE = re.compile(
    r"[A-Za-z0-9._%+-]+@"
    r"(?!\d+x[.](?:png|jpe?g|gif|webp|svg|avif|bmp|ico)(?![A-Za-z0-9-]|[.][A-Za-z0-9-]))"
    r"([A-Za-z0-9-]+(?:[.][A-Za-z0-9-]+)*[.](?:[A-Za-z]{2,}|xn--[A-Za-z0-9-]+))"
    r"(?![A-Za-z0-9-])"
)
# 鍵の形。readiness_scan.py の SECRET_PATTERNS と同じ型。
KEY_SHAPE_RES = (
    # レビュー3C 高6: 単語の途中（risk-・desk-）では当てず、本体に数字を1つ以上求める
    re.compile(r"(?<![A-Za-z0-9])sk-(?=[A-Za-z0-9_-]*[0-9])[A-Za-z0-9_-]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"(?:AKIA|ASIA)[0-9A-Z]{16}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY"),
    # レビュー3C 中以下: Google・GitLab・Hugging Face・Stripe・xAI の鍵の形
    re.compile(r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{35}"),
    re.compile(r"(?<![A-Za-z0-9])glpat-[0-9A-Za-z_-]{20,}"),
    re.compile(r"(?<![A-Za-z0-9])hf_[A-Za-z0-9]{30,}"),
    re.compile(r"(?<![A-Za-z0-9])[rs]k_live_[0-9A-Za-z]{20,}"),
    re.compile(r"(?<![A-Za-z0-9])xai-[A-Za-z0-9]{40,}"),
)
# 実ホームパスの例外にしてよいのは、個人でない固定の利用者名だけ。
# GitHub Actions のホスト型ランナーの利用者名は runner で固定。
# レビュー3C 高8 の提案（2026-10-24 15:29 人承認）: 例示とコンテナで決まって使う利用者名
# （例示の user、devcontainer の vscode、docker の node）も外す。macOS の共有フォルダは
# _path_user_exempt で大文字の Shared だけ外す。
DEFAULT_ALLOWED_HOME_USERS = frozenset({"runner", "user", "vscode", "node"})
_MAC_SHARED_USER = "Shared"


def _home_user(match: re.Match) -> str:
    value = match.group()
    tail = re.split(r"[/\\]+", value.rstrip("/\\"))[-1]
    return tail.strip("\"'")


# 敵対的レビュー H3: 大文字小文字を問わない形と WSL のドライブ配下のユーザー置き場。
# 前が英数字・点・ハイフン・スラッシュなら URL の一部（api.example.com/users/... など）として見ない。
# レビュー3C 重大1: 前を見る条件は ASCII だけ（かな漢字の直後のパスも止める）。
_ASCII_PATH_BEFORE = r"(?<![A-Za-z0-9_./\\-])"
_PATH_USER = r"(?P<user>[^/\\\s'\"]+)"
EXTRA_PATH_RES = (
    re.compile(_ASCII_PATH_BEFORE + r"/us" r"ers/" + _PATH_USER, re.I),
    # 大文字の /Users/ は macOS のホームだけなので、点・下線の直後（1./・_/）も止める
    re.compile(r"(?<![A-Za-z0-9])/Us" r"ers/" + _PATH_USER),
    # 高4: 逆斜線で区切ったホームも見る
    re.compile(_ASCII_PATH_BEFORE + r"[/\\]+ho" r"me[/\\]+" + _PATH_USER, re.I),
    re.compile(r"/mnt/[a-z]/us" r"ers/" + _PATH_USER, re.I),
    # レビュー3C 中以下: /var・/export の下のホーム、外付けの macOS、共有フォルダの URL
    re.compile(r"(?<![A-Za-z0-9_.-])/(?:var|export)/ho" r"me/" + _PATH_USER),
    re.compile(r"(?<![A-Za-z0-9_.-])/Volumes/[^/\s]+/Us" r"ers/" + _PATH_USER),
    re.compile(
        r"(?:smb|afp|nfs|cifs)://[^/\s]+/(?:us" r"ers|ho" r"me)/" + _PATH_USER, re.I
    ),
    re.compile(r"(?<![a-z])[a-z]:[/\\]+us" r"ers[/\\]+" + _PATH_USER, re.I),
    # 高3: 道具のリンク（vscode://file/…・cursor://file/…・file://localhost/…）
    re.compile(
        r"(?:[a-z][a-z0-9+.-]*://file|file://localhost)/+(?:us"
        r"ers|ho"
        r"me)/" + _PATH_USER,
        re.I,
    ),
    # 高4: WSL の UNC パス（wsl$ と wsl.localhost の下のホーム）
    re.compile(
        r"[/\\]{2}wsl(?:\$|[.]localhost)[/\\]+[^/\\\s]+[/\\]+ho"
        r"me[/\\]+" + _PATH_USER,
        re.I,
    ),
    # 高3: 道具が / を - に置き換えて符号化したホーム（Claude のプロジェクト置き場の名前など）
    re.compile(
        r"(?<![^/\\\s'\"=:(\[])(?:[A-Za-z]-)?-Us"
        r"ers-(?P<user>[A-Za-z0-9._]+)"
        r"(?=[-/\\\s'\"]|$)",
        re.M,
    ),
    re.compile(r"(?<![^/\\\s'\"=:(\[])-ho" r"me-(?P<user>[A-Za-z0-9._]+)-"),
)
# 高7・高8: 例示の記号（<user>・$USER・${USER}・{id}・:id）で始まる利用者名は実ホームとして見ない。
# HTTP の動詞（GET・POST など）の直後のホームは止める（人の承認の範囲外。品質係の下見）。
_PLACEHOLDER_USER_START = ("<", "$", "{", ":")
# Web の経路（2026-10-24 15:29 人承認）: 人が承認した `.get(` と `href=` の引用符の中で、/home/ のあとに
# 経路の名前が1つだけ続いて引用符が閉じる形（app.get の中の index の経路など）だけ実ホームとして見ない。
# ほかの呼び出し（.post( など）・属性（path=・url=・to=・redirect= など）、/home/ の下に続きがある形、
# 経路の文脈でない引用符の中は止めたまま。ubuntu も止めたまま。
_ROUTE_BEFORE = re.compile(
    r"(?:[.]get\s*\(\s*|(?<![A-Za-z0-9_-])href\s*=\s*\{?\s*)[\"'`]$",
    re.I,
)
_ROUTE_HOME_RE = re.compile(
    rf"/{LINUX_DIRECTORY_COMPONENT}/(?P<name>[a-z0-9_-]+)[\"'`?#]"
)
_ROUTE_NEVER = frozenset({"ubuntu"})


def _path_user_exempt(candidate: str, start: int, user: str, allowed) -> bool:
    user = user.strip("\"'")
    if (
        user.casefold() in allowed
        or (user == _MAC_SHARED_USER and _mac_shared_dir(candidate, start))
        or user.startswith(_PLACEHOLDER_USER_START)
    ):
        return True
    return _web_route(candidate, start)


# macOS の共有フォルダは、前にドライブも逆斜線も無い、斜線で区切った Users の下の Shared だけ外す。
# Windows のドライブ付き・逆斜線の形と、Linux の home の下の Shared は利用者名として止めたまま。
_MAC_SHARED_DIR_RE = re.compile(rf"/{USER_DIRECTORY_COMPONENT}/Shared(?![^/\\\s'\"])")
_DRIVE_OR_BACKSLASH_BEFORE = re.compile(r"(?:[A-Za-z]:|\\)$")


def _mac_shared_dir(candidate: str, start: int) -> bool:
    return (
        _MAC_SHARED_DIR_RE.match(candidate, start) is not None
        and not _PATH_GRAMMAR.macos_shared_parent_matches(candidate[start:])
        and _DRIVE_OR_BACKSLASH_BEFORE.search(candidate[max(0, start - 2) : start])
        is None
    )


def _web_route(candidate: str, start: int) -> bool:
    slash = candidate.find("/", start)
    if slash < 0 or slash - start > 1:
        return False
    route = _ROUTE_HOME_RE.match(candidate, slash)
    return (
        route is not None
        and route.group("name") not in _ROUTE_NEVER
        and _ROUTE_BEFORE.search(candidate[max(0, slash - 40) : slash]) is not None
    )


def shape_findings(text: str, allow_home_users=DEFAULT_ALLOWED_HOME_USERS) -> list[str]:
    """形だけで判定し、種類だけ返す。値は返さない。符号化・全角・連結の写しも見る。"""
    kinds: list[str] = []
    allowed = {u.casefold() for u in allow_home_users}
    candidates = text_variants(text)
    if any(
        not _path_user_exempt(c, m.start(), _home_user(m), allowed)
        for c in candidates
        for r in _PATH_GRAMMAR.PATH_PATTERNS
        for m in r.finditer(c)
    ) or any(
        not _path_user_exempt(c, m.start(), m.group("user"), allowed)
        for c in candidates
        for r in EXTRA_PATH_RES
        for m in r.finditer(c)
    ):
        kinds.append("実ホームパスの形")
    if any(
        personal_mail_domain(m.group(1))
        for c in candidates
        for m in MAIL_RE.finditer(c)
    ):
        kinds.append("個人メールの形")
    if any(r.search(c) for c in candidates for r in KEY_SHAPE_RES):
        kinds.append("鍵の形")
    return kinds


PUBLIC_POLICY_SCHEMAS = (
    "public-commit-identities/v1",
    "repo-preflight.identity-policy/v1",
)
REPO_POLICY_PATH = ".repo-preflight/identity-policy.json"
DEFAULT_PUBLIC_POLICY = (
    Path(__file__).resolve().parent.parent
    / "references"
    / "public-commit-identities.json"
)


@dataclass(frozen=True)
class PublicPolicy:
    """通してよい名義の一覧（完全一致）と、ホームパスの固定利用者名の例外。"""

    identities: frozenset
    allow_home_users: frozenset = DEFAULT_ALLOWED_HOME_USERS
    # 記録者（committer）にだけ許す名義（GitHub の Web 操作の記録者など。作者・署名行には使えない）
    committer_only: frozenset = frozenset()

    def __contains__(self, identity: str) -> bool:
        return identity in self.identities

    def allows(self, identity: str, role: str) -> bool:
        if identity in self.identities:
            return True
        return role == "コミッター" and identity in self.committer_only

    @property
    def emails(self) -> frozenset:
        """名簿にあるメールだけ（小文字）。本文に出てよいのはこれと予約ドメインだけ。"""
        return frozenset(
            v.rsplit("<", 1)[1].rstrip(">").casefold()
            for v in self.identities | self.committer_only
        )


def parse_public_policy(raw: str) -> PublicPolicy:
    data = json.loads(raw)
    if not isinstance(data, dict) or set(data) - {
        "$schema",
        "schema",
        "identities",
        "allow_home_users",
        "committer_only",
    }:
        raise ValueError("public_policy_invalid")
    if data.get("schema", PUBLIC_POLICY_SCHEMAS[0]) not in PUBLIC_POLICY_SCHEMAS:
        raise ValueError("public_policy_invalid")
    identities = data.get("identities")
    homes = data.get("allow_home_users", [])
    committer_only = data.get("committer_only", [])
    for values in (identities, homes, committer_only):
        if not isinstance(values, list) or any(
            not isinstance(v, str) or not v.strip() or identity_has_controls(v)
            for v in values
        ):
            raise ValueError("public_policy_invalid")
    if not identities or any(
        not re.fullmatch(r"[^<>]+ <[^<>\s]+>", v.strip())
        for v in [*identities, *committer_only]
    ):
        raise ValueError("public_policy_invalid")
    # 利用者名は1成分だけ。区切りや空白で別のpathを許す入口にしない。
    if any(not re.fullmatch(r"[A-Za-z0-9._-]+", v) for v in homes):
        raise ValueError("public_policy_invalid")
    for value in [*identities, *committer_only]:
        email = value.strip().rsplit("<", 1)[1].rstrip(">")
        if personal_mail_domain(email.rsplit("@", 1)[-1]):
            raise ValueError("public_policy_personal_mail")
    return PublicPolicy(
        frozenset(v.strip() for v in identities),
        DEFAULT_ALLOWED_HOME_USERS | frozenset(homes),
        frozenset(v.strip() for v in committer_only),
    )


def load_public_policy(path=None, repo: str = ".") -> PublicPolicy:
    """明示file か、同梱の既定一覧。名簿はリポに置かない（リポ側の一覧では広げられない）。

    `repo` は互換のために受け取るだけで使わない。リポの .repo-preflight/identity-policy.json は読まない。
    """
    del repo
    if path is None:
        path = DEFAULT_PUBLIC_POLICY
    with open(path, encoding="utf-8") as stream:
        return parse_public_policy(stream.read())


@dataclass
class Policy:
    allow_emails: list[str] = field(default_factory=list)  # 完全一致
    allow_email_res: list[re.Pattern] = field(default_factory=list)
    allow_names: list[str] = field(default_factory=list)
    deny_res: list[re.Pattern] = field(default_factory=list)  # 個人の型（非公開）
    allow_path_res: list[re.Pattern] = field(
        default_factory=list
    )  # 箱の作業場など許す型
    deny_email_sha256s: list[str] = field(default_factory=list)


def load_policy() -> Policy:
    raw = None
    p = os.environ.get("PREFLIGHT_PRIVATE_PATTERNS_FILE")
    if p:
        with open(p, encoding="utf-8") as stream:
            raw = stream.read()
    elif os.environ.get("PREFLIGHT_PRIVATE_PATTERNS"):
        raw = os.environ["PREFLIGHT_PRIVATE_PATTERNS"]
    if not raw:
        raise SystemExit("設定なし: 非公開の型設定が読めません（失敗扱い）")
    d = json.loads(raw)
    if not isinstance(d, dict):
        raise ValueError("private_policy_object_required")
    if set(d) - {
        "allow_emails",
        "allow_email_patterns",
        "allow_names",
        "deny_patterns",
        "allow_path_patterns",
        "reject_all_coauthors",  # 廃止した旧キー。登録済みの設定を壊さないよう読み捨てる
        "deny_email_sha256s",
    }:
        raise ValueError("private_policy_unknown_key")
    for key in (
        "allow_emails",
        "allow_email_patterns",
        "allow_names",
        "deny_patterns",
        "allow_path_patterns",
        "deny_email_sha256s",
    ):
        values = d.get(key, [])
        if not isinstance(values, list) or any(
            not isinstance(value, str) or not value.strip() for value in values
        ):
            raise ValueError("private_policy_list_invalid")
    if not d.get("allow_emails") and not d.get("allow_email_patterns"):
        raise ValueError("private_policy_email_allowlist_required")
    if any(
        not re.fullmatch(r"[0-9a-fA-F]{64}", value)
        for value in d.get("deny_email_sha256s", [])
    ):
        raise ValueError("private_policy_email_hash_invalid")
    c = lambda xs: [re.compile(x, re.I) for x in xs]
    return Policy(
        allow_emails=[e.lower() for e in d.get("allow_emails", [])],
        allow_email_res=c(d.get("allow_email_patterns", [])),
        allow_names=d.get("allow_names", []),
        deny_res=c(d.get("deny_patterns", [])),
        allow_path_res=c(d.get("allow_path_patterns", [])),
        deny_email_sha256s=[v.lower() for v in d.get("deny_email_sha256s", [])],
    )


def email_ok(pol: Policy, email: str) -> bool:
    if identity_has_controls(email):
        return False
    e = email.strip().casefold()
    if hashlib.sha256(e.encode("utf-8")).hexdigest() in pol.deny_email_sha256s:
        return False
    return e in pol.allow_emails or any(r.fullmatch(e) for r in pol.allow_email_res)


def masked_identity_name(name: str) -> bool:
    """伏せ字はログ表示にだけ使い、登録可能な名義として扱わない。"""
    normalized = unicodedata.normalize("NFKC", name).strip()
    return normalized.strip("[](){}<>【】 ").casefold() == "redacted"


def identity_has_controls(value: str) -> bool:
    return any(unicodedata.category(char) in {"Cc", "Cf", "Cs"} for char in value)


def parse_trailer(value: str) -> tuple[str, str] | None:
    """strip 前に制御文字を拒否し、名義とメール以外の末尾を許さない。"""
    if identity_has_controls(value):
        return None
    match = re.fullmatch(r" *([^<>]+?) *<([^<>\s]+)> *", value)
    if not match or not match.group(1).strip():
        return None
    return match.group(1).strip(), match.group(2)


# 開発道具が共著者行に付ける明示のメール（noreply の形でないもの）。足すときはここだけ。
TOOL_COAUTHOR_EMAILS = frozenset({"cursoragent" + chr(64) + "cursor.com"})


def tool_coauthor_email(email: str) -> bool:
    """開発道具の共著者メールか。noreply の形（GitHub の noreply ドメイン、local 部に noreply / no-reply）か、明示の一覧。"""
    e = email.strip().casefold()
    local, _, domain = e.rpartition("@")
    return (
        e in TOOL_COAUTHOR_EMAILS
        or domain == "users.noreply.github.com"
        or re.search(r"no-?reply", local) is not None
    )


# 共著者メールの形。local 部は「[bot]」などの括弧も許す（GitHub の bot の noreply）。ドメインは MAIL_RE と同じ。
_COAUTHOR_EMAIL_RE = re.compile(
    r"[^\s<>@]+@[A-Za-z0-9-]+(?:[.][A-Za-z0-9-]+)*[.](?:[A-Za-z]{2,}|xn--[A-Za-z0-9-]+)"
)


def coauthor_email_problem(email: str, listed: frozenset | set) -> str | None:
    """共著者行のメールが通らない理由。通すなら None。

    通すのは、名簿（listed）にある、道具の noreply・明示の一覧、予約ドメインのどれか。
    返す種類は shape（メールの形でない）・personal（個人メール）・unlisted（名簿にない）。
    """
    if not _COAUTHOR_EMAIL_RE.fullmatch(email):
        return "shape"
    e = email.strip().casefold()
    domain = e.rsplit("@", 1)[-1].rstrip(".")
    if personal_mail_domain(domain):
        return "personal"
    if tool_coauthor_email(e) or e in listed or RESERVED_MAIL_DOMAIN_RE.search(domain):
        return None
    return "unlisted"


def scan_text(pol: Policy, text: str, where: str) -> list[str]:
    """本文（コミット本文・PR題名と本文・コメント）を検査。見つけた中身は出さず種類だけ返す。"""
    out = []
    for m in TRAILER_RE.finditer(text):
        kind, val = m.group(1).lower(), m.group(2)
        parsed = parse_trailer(val)
        if kind == "co-authored-by":
            # 共著者行は受け入れる（開発道具の自動の共著者行も含む）。
            # 止めるのは、形不正・伏せ字・照合リストの個人名義・名簿にないメール。
            # 個人メールの形と個人の型は、本文全体の検査が見る。
            if not parsed:
                out.append(f"{where}: 共同作者行の形が不正")
                continue
            if masked_identity_name(parsed[0]):
                out.append(f"{where}: 共同作者行が伏せ字")
            problem = coauthor_email_problem(
                parsed[1],
                {parsed[1].strip().casefold()} if email_ok(pol, parsed[1]) else set(),
            )
            if (
                hashlib.sha256(parsed[1].strip().casefold().encode("utf-8")).hexdigest()
                in pol.deny_email_sha256s
            ):
                out.append(f"{where}: 共同作者行が個人名義")
            elif problem == "shape":
                out.append(f"{where}: 共同作者行の形が不正")
            elif problem == "unlisted":
                out.append(f"{where}: 名簿にないメールの形")
            continue
        if parsed and masked_identity_name(parsed[0]):
            out.append(f"{where}: {kind}の名義が伏せ字")
        if (
            not parsed
            or not email_ok(pol, parsed[1])
            or (pol.allow_names and parsed[0] not in pol.allow_names)
        ):
            out.append(f"{where}: 許可外の{kind}行")
    for kind in shape_findings(text):
        # パスは下の非公開policy付きの判定、鍵は秘密検査が持つ。二重に数えない。
        if kind not in {"実ホームパスの形", "鍵の形"}:
            out.append(f"{where}: {kind}")
    for r in pol.deny_res:
        if r.search(text):
            out.append(f"{where}: 個人の型に一致")
            break
    for r in GENERIC_PATH_RES:
        for m in r.finditer(text):
            if not any(a.match(text, m.start()) for a in pol.allow_path_res):
                out.append(f"{where}: 実在パスの型")
                break
    return out


def check_identity(
    pol: Policy, name: str, email: str, role: str, where: str
) -> list[str]:
    out = []
    if identity_has_controls(name) or identity_has_controls(email):
        out.append(f"{where}: {role}の名義に制御文字")
    if masked_identity_name(name):
        out.append(f"{where}: {role}の名義が伏せ字")
    if not email_ok(pol, email):
        out.append(f"{where}: {role}のメールが許可外")
    if pol.allow_names and name not in pol.allow_names:
        out.append(f"{where}: {role}の名前が許可外")
    if any(r.search(f"{name} {email}") for r in pol.deny_res):
        out.append(f"{where}: {role}が個人の型に一致")
    return out


def identity_git_command(repo: str, *a: str):
    # Preserve the explicit repository even when a caller carries Git's directory overrides.
    env = dict(os.environ)
    for key in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_INDEX_FILE",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    ):
        env.pop(key, None)
    return (
        [
            "git",
            "--no-replace-objects",
            "-C",
            repo,
            "-c",
            "core.fsmonitor=false",
            "-c",
            "log.showSignature=false",
            "-c",
            "i18n.logOutputEncoding=UTF-8",
            *a,
        ],
        env,
    )


def git(repo: str, *a: str) -> str:
    command, env = identity_git_command(repo, *a)
    return subprocess.run(
        command,
        check=True,
        capture_output=True,
        env=env,
    ).stdout.decode("utf-8")


def commit_ids(repo: str, rng: str | Sequence[str], run_git) -> list[str]:
    output = run_git(repo, "rev-list", *((rng,) if isinstance(rng, str) else rng))
    if not isinstance(output, str):
        raise ValueError("identity_commit_list_invalid")
    if not output:
        return []
    ids = output.removesuffix("\n").split("\n")
    if any(not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", oid) for oid in ids):
        raise ValueError("identity_commit_list_invalid")
    return ids


def parse_commit_identity(value: str) -> tuple[str, str]:
    if identity_has_controls(value):
        raise ValueError("identity_commit_header_invalid")
    match = re.fullmatch(
        r"([^<>]+) <([^<>\s]+)> (-?[0-9]+) ([+-])([0-9]{2})([0-9]{2})", value
    )
    if (
        not match
        or not match.group(1).strip()
        or int(match.group(5)) > 23
        or int(match.group(6)) > 59
    ):
        raise ValueError("identity_commit_header_invalid")
    return match.group(1), match.group(2)


def parse_raw_commit(raw: str):
    """Parse stored commit identities and body without changing raw framing."""
    if not isinstance(raw, str) or "\n\n" not in raw:
        raise ValueError("identity_commit_header_invalid")
    headers, body = raw.split("\n\n", 1)
    identities = {}
    previous = None
    # LF only: splitlines() would also consume controls that must be rejected.
    for line in headers.split("\n"):
        if line.startswith(" "):
            if previous is None or previous in {"author", "committer"}:
                raise ValueError("identity_commit_header_invalid")
            continue
        key, separator, value = line.partition(" ")
        if not separator or not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*", key):
            raise ValueError("identity_commit_header_invalid")
        previous = key
        if key in {"author", "committer"}:
            if key in identities:
                raise ValueError("identity_commit_header_invalid")
            identities[key] = parse_commit_identity(value)
    if set(identities) != {"author", "committer"}:
        raise ValueError("identity_commit_header_invalid")
    return identities, body


def read_batch_commit(stream, oid: str) -> str:
    header = stream.readline(128)
    match = re.fullmatch(
        oid.encode("ascii") + rb" commit (0|[1-9][0-9]{0,18})\n", header
    )
    if not match:
        raise ValueError("identity_commit_batch_invalid")
    # Read only one object, in chunks: even a truncated, oversized length
    # must not cause an allocation for bytes we have not received.
    remaining = int(match[1])
    body = bytearray()
    while remaining:
        chunk = stream.read(min(remaining, 65536))
        if not chunk:
            raise ValueError("identity_commit_batch_invalid")
        body.extend(chunk)
        remaining -= len(chunk)
    if stream.read(1) != b"\n":
        raise ValueError("identity_commit_batch_invalid")
    return body.decode("utf-8")


def batch_commit_texts(repo: str, ids, command_fn=None):
    command, env = (command_fn or identity_git_command)(repo, "cat-file", "--batch")
    with subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
    ) as proc:
        try:
            for oid in ids:
                proc.stdin.write(oid.encode("ascii") + b"\n")
                proc.stdin.flush()
                yield oid, read_batch_commit(proc.stdout, oid)
            proc.stdin.close()
            if proc.stdout.read(1) or proc.wait() != 0:
                raise ValueError("identity_commit_batch_invalid")
        finally:
            if proc.poll() is None:
                proc.kill()


def raw_commits(repo: str, rng: str | Sequence[str], run_git, *, batch_command=None):
    """整形ログの区切り文字に依存せず、保存された commit の名義と本文を読む。"""
    ids = commit_ids(repo, rng, run_git)
    if not ids:
        return
    # Injected readers own their Git invocation and isolation policy.
    records = (
        batch_commit_texts(repo, ids, batch_command)
        if batch_command is not None or run_git is git
        else ((oid, run_git(repo, "cat-file", "commit", oid)) for oid in ids)
    )
    for oid, raw in records:
        identities, body = parse_raw_commit(raw)
        yield oid, *identities["author"], *identities["committer"], body


@functools.lru_cache(maxsize=1)
def _local_guard():
    spec = importlib.util.spec_from_file_location(
        "_preflight_diagnostic_local_guard",
        Path(__file__).with_name("local_identity_guard.py"),
    )
    guard = sys.modules.get(spec.name)
    if (
        guard is None
        or Path(getattr(guard, "__file__", "")).resolve() != Path(spec.origin).resolve()
    ):
        guard = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = guard
        spec.loader.exec_module(guard)
    return guard


@functools.lru_cache(maxsize=1)
def _diagnostic_credential_filter():
    spec = importlib.util.spec_from_file_location(
        "_preflight_diagnostic_credential_rules",
        Path(__file__).with_name("readiness_scan.py"),
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(spec.name, None)
        raise
    return module._evidence_label_is_sensitive


@functools.lru_cache(maxsize=1)
def _local_path_filter():
    guard = _local_guard()
    identities = guard.collect_identities()
    return lambda path: guard.redact(path, identities) != path or bool(
        guard.find_hits(path, identities)
    )


class Diagnostics:
    """Optional location hints. Neither a hint nor its budget changes any verdict."""

    def __init__(self, policy=None, max_findings=50):
        self.policy = policy
        self.max_findings = max(0, max_findings)
        self.findings = []
        self.truncated = 0
        self.rows_left = 2500
        self.chars_left = 250_000

    def safe_path(self, path):
        if (
            not path
            or len(path) > 256
            or not all(c.isalnum() or c in "_./ -" for c in path)
            or unicodedata.normalize("NFKC", path) != path
            or any(part in {"", ".", ".."} for part in path.split("/"))
            or path != path.strip()
            or shape_findings("/" + path)
            or any(r.search(path) for r in getattr(self.policy, "deny_res", ()))
        ):
            return None
        try:
            return (
                None
                if _local_path_filter()(path)
                or _diagnostic_credential_filter()(path.encode("utf-8"))
                else path
            )
        except (
            OSError,
            ImportError,
            ValueError,
            AttributeError,
            RuntimeError,
            SyntaxError,
            subprocess.SubprocessError,
        ):
            return None

    def add(
        self, kind, source, *, commit=None, path=None, line=None, field=None, rule=None
    ):
        if len(self.findings) >= self.max_findings:
            self.truncated += 1
            return
        self.findings.append(
            dict(
                kind=kind,
                source=source,
                commit=(
                    commit[:8]
                    if commit and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit)
                    else None
                ),
                path=self.safe_path(path),
                line=line,
                field=field,
                rule=rule,
            )
        )

    def as_report(self):
        return {"findings": self.findings, "findings_truncated": self.truncated}

    def locate(self, kinds, source, rows, classify, *, commit=None):
        """Search bounded rows only after an aggregate hit. Unresolved kinds stay visible."""
        pending = set(kinds)
        found = set()
        if not pending:
            return
        if TOO_LARGE_KIND in pending:
            self.add(TOO_LARGE_KIND, source, commit=commit)
            return
        for path, line, value in rows:
            if (
                self.rows_left < 1
                or len(value) > self.chars_left
                or len(self.findings) >= self.max_findings
            ):
                self.truncated += 1
                break
            self.rows_left -= 1
            self.chars_left -= len(value)
            for kind in dict.fromkeys(classify(value)):
                if kind in pending:
                    self.add(kind, source, commit=commit, path=path, line=line)
                    found.add(kind)
        for kind in dict.fromkeys(kinds):
            if kind not in found:
                self.add(kind, source + "_unlocated", commit=commit)


def _text_issues(policy, body, where, source, diagnostics, commit=None):
    private = isinstance(policy, Policy)
    check = scan_text if private else check_public_text
    issues = check(policy, body, where)
    if diagnostics is None or not issues:
        return issues
    prefix = where + ": "
    kinds = [i.removeprefix(prefix) for i in issues]
    if private and "個人の型に一致" in kinds:
        for index, pattern in enumerate(policy.deny_res):
            m = pattern.search(body)
            if m:
                start, end = m.span()
                line = (
                    None if "\n" in body[start:end] else body.count("\n", 0, start) + 1
                )
                diagnostics.add(
                    "個人の型に一致",
                    source if line else source + "_unlocated",
                    commit=commit,
                    line=line,
                    rule=f"deny_patterns[{index}]",
                )
                break
        kinds.remove("個人の型に一致")
    diagnostics.locate(
        kinds,
        source,
        ((None, n, row) for n, row in enumerate(body.split("\n"), 1)),
        lambda row: [i.removeprefix(": ") for i in check(policy, row, "")],
        commit=commit,
    )
    return issues


def _identity_field(policy, name, email, role):
    field = "author" if role == "作者" else "committer"
    allowed = policy.identities | (
        policy.committer_only if role == "コミッター" else frozenset()
    )
    known_name = any(v.startswith(name + " <") for v in allowed)
    known_email = any(v.endswith(" <" + email + ">") for v in allowed)
    if known_name != known_email:
        return field + (".email" if known_name else ".name")
    return field + ".identity"


def check_range(
    pol: Policy,
    repo: str,
    rng: str | Sequence[str],
    *,
    identity_rng: str | None = None,
    git_fn=None,
    diagnostics=None,
) -> list[str]:
    """PRの全コミット（基点..HEAD）を1件ずつ検査。マージコミットも含める。"""
    run_git = git if git_fn is None else git_fn
    identity_commits = (
        set(commit_ids(repo, identity_rng, run_git))
        if identity_rng is not None
        else None
    )
    out = []
    for h, an, ae, cn, ce, body in raw_commits(repo, rng, run_git):
        w = h[:8]
        if identity_commits is None or h in identity_commits:
            for name, email, role, field in (
                (an, ae, "作者", "author"),
                (cn, ce, "コミッター", "committer"),
            ):
                problems = check_identity(pol, name, email, role, w)
                out += problems
                if diagnostics is not None:
                    for issue in problems:
                        kind = issue.removeprefix(w + ": ")
                        suffix = (
                            "email"
                            if "メール" in kind
                            else (
                                "name"
                                if "名前" in kind or "伏せ字" in kind
                                else "identity"
                            )
                        )
                        rule = (
                            next(
                                (
                                    f"deny_patterns[{i}]"
                                    for i, r in enumerate(pol.deny_res)
                                    if r.search(name + " " + email)
                                ),
                                None,
                            )
                            if "個人の型" in kind
                            else None
                        )
                        diagnostics.add(
                            kind,
                            "commit_identity",
                            commit=h,
                            field=field + "." + suffix,
                            rule=rule,
                        )
        out += _text_issues(pol, body, w + " 本文", "commit_message", diagnostics, h)
    return out


def _public_policy(allowed_identities) -> PublicPolicy:
    if isinstance(allowed_identities, PublicPolicy):
        return allowed_identities
    return PublicPolicy(frozenset(allowed_identities))


# 例示用に予約されたドメイン（RFC 2606 / 6761）。実在の人に届かないので本文に出てよい。
# .local は外さない（git が自動で作る「名前@端末名.local」に端末名と個人名が出るため）。
RESERVED_MAIL_DOMAIN_RE = re.compile(
    r"(?:^|[.])(?:example(?:[.](?:com|net|org))?|invalid|test|localhost)$", re.I
)
# ssh の git 利用者（clone 手順のホスト名の前の git）。個人メールの形は別に見る。
# 外すのは ssh の参照の形だけ：直後が「:」と経路の文字（scp の形）か、直前が ssh://。
# GitHub の共有ログイン git@github.com は個人の連絡先ではないので、本文では形を問わず外す。
# 作者・記録者・署名の名義の確かめには使わない。ただの連絡先の git@会社のドメイン は名簿に無ければ止める。
SSH_GIT_LOCAL = "git"
_SSH_SCP_AFTER = re.compile(r":[A-Za-z0-9~_./-]")


def _ssh_git_reference(candidate: str, m: re.Match) -> bool:
    if m.group(0).split("@", 1)[0] != SSH_GIT_LOCAL:
        return False
    if m.group(1).casefold().rstrip(".") == "github.com":
        return True
    return _SSH_SCP_AFTER.match(candidate, m.end()) is not None or candidate[
        : m.start()
    ].casefold().endswith("ssh://")


def unlisted_mail_found(text: str, policy: "PublicPolicy") -> bool:
    """名簿にないメールの形があるか。会社・組織のドメインも、名簿に無ければ止める。"""
    allowed = policy.emails
    for candidate in text_variants(text):
        for m in MAIL_RE.finditer(candidate):
            domain = m.group(1).casefold().rstrip(".")
            if personal_mail_domain(domain):
                continue  # 「個人メールの形」として別に数える
            if RESERVED_MAIL_DOMAIN_RE.search(domain):
                continue
            if _ssh_git_reference(candidate, m):
                continue
            if m.group(0).casefold().rstrip(".") not in allowed:
                return True
    return False


# 敵対的レビュー H6: CI を飛ばす印（GitHub が見る [skip ci] 系と skip-checks 行）
SKIP_CI_RE = re.compile(
    r"\[(?:skip[ _-]?ci|ci[ _-]?skip|no[ _-]?ci|skip[ _-]?actions|actions[ _-]?skip)\]"
    r"|^[ \t]*skip-checks[ \t]*:[ \t]*true",
    re.I | re.M,
)


def check_public_text(allowed_identities, text: str, where: str) -> list[str]:
    """本文（コミット本文・PR題名と本文・コメント）の公開検査。非公開policyは使わない。"""
    policy = _public_policy(allowed_identities)
    issues = []
    normal = unicodedata.normalize("NFKC", text)
    # 署名行（〜-by:）は下で見るので、名簿にないメールの数え方から外す
    if unlisted_mail_found(PUBLIC_TRAILER_RE.sub("", normal), policy):
        issues.append(f"{where}: 名簿にないメールの形")
    if SKIP_CI_RE.search(normal):
        issues.append(f"{where}: CI を飛ばす指示")
    for trailer in PUBLIC_TRAILER_RE.finditer(normal):
        parsed = parse_trailer(trailer.group(2))
        if trailer.group(1).casefold() == "co-authored-by":
            # 共著者行は受け入れる。止めるのは形不正・伏せ字・名簿にないメール。
            # 個人メールの形は下の shape_findings が本文全体で見る。
            if not parsed:
                issues.append(f"{where}: 共同作者行の形が不正")
                continue
            if masked_identity_name(parsed[0]):
                issues.append(f"{where}: 共同作者行が伏せ字")
            problem = coauthor_email_problem(parsed[1], policy.emails)
            if problem == "shape":
                issues.append(f"{where}: 共同作者行の形が不正")
            elif problem == "unlisted":
                issues.append(f"{where}: 名簿にないメールの形")
            continue
        if (
            not parsed
            or masked_identity_name(parsed[0])
            or f"{parsed[0]} <{parsed[1]}>" not in policy
        ):
            issues.append(f"{where}: 作者情報の行が公開許可名義と不一致")
    issues += [
        f"{where}: {kind}" for kind in shape_findings(text, policy.allow_home_users)
    ]
    return issues


def check_public_range(
    allowed_identities,
    repo,
    rng,
    *,
    git_fn=None,
    batch_command=None,
    diffs=False,
    exceptions=None,
    diagnostics=None,
):
    """非公開policyを使わず、許可名義の一覧と形だけで判定する（pre-push とCIの共通の中身）。

    diffs=True で、各コミットが足した行も同じ形で見る（pre-push と --range 入口）。
    readiness の全履歴走査は自前の秘密・個人パス検査があるので既定は見ない。
    """
    policy = _public_policy(allowed_identities)
    run_git = git if git_fn is None else git_fn
    fixture_exceptions = load_fixture_exceptions(exceptions) if diffs else {}
    issues = []
    for oid, an, ae, cn, ce, body in raw_commits(
        repo, rng, run_git, batch_command=batch_command
    ):
        for name, email, role in [(an, ae, "作者"), (cn, ce, "コミッター")]:
            if masked_identity_name(name) or not policy.allows(
                f"{name} <{email}>", role
            ):
                issues.append(f"{oid[:8]}: {role}が公開許可名義と不一致")
                if diagnostics is not None:
                    diagnostics.add(
                        "公開許可名義と不一致",
                        "commit_identity",
                        commit=oid,
                        field=_identity_field(policy, name, email, role),
                    )
        issues += _text_issues(
            policy, body, oid[:8], "commit_message", diagnostics, oid
        )
        if diffs:
            skip = _exception_skipper(repo, oid, fixture_exceptions)
            diff = _commit_diff(repo, oid, run_git)
            issues += _diagnose_diff(
                policy,
                diff,
                skip,
                f"{oid[:8]}: 差分に",
                "commit_diff",
                diagnostics,
                oid,
            )
            paths = run_git(
                repo, "show", "--format=", *_PATH_NAME_ARGS, "--first-parent", oid
            )
            issues += _diagnose_paths(
                policy, paths, f"{oid[:8]}: ファイル名に", diagnostics, oid
            )
            numstat = run_git(
                repo,
                "show",
                "--format=",
                "--numstat",
                "-z",
                "--no-renames",
                "--diff-filter=AM",
                "--first-parent",
                oid,
            )
            if isinstance(numstat, str) and new_binary_count(numstat, skip):
                issues.append(f"{oid[:8]}: {NEW_BINARY_KIND}")
                if diagnostics is not None:
                    diagnostics.add(NEW_BINARY_KIND, "binary", commit=oid)
    return issues


# 敵対的レビュー H3: 中身を形で読めないファイル（画像・圧縮・PDF・ノートの出力など）は、
# 足したり変えたりしたら人の承認待ちとして止める。ファイル名は出さず件数だけ。
NEW_BINARY_KIND = "読めない形のファイル（画像・圧縮・PDF・ノートなど。人の承認が要る）"
OPAQUE_EXTENSIONS = frozenset(
    {
        "png",
        "jpg",
        "jpeg",
        "gif",
        "webp",
        "heic",
        "heif",
        "tif",
        "tiff",
        "bmp",
        "ico",
        "psd",
        "pdf",
        "zip",
        "gz",
        "tgz",
        "bz2",
        "xz",
        "zst",
        "7z",
        "rar",
        "tar",
        "jar",
        "whl",
        "ipynb",
        "docx",
        "xlsx",
        "pptx",
        "odt",
        "sqlite",
        "sqlite3",
        "db",
        "mov",
        "mp4",
        "mp3",
        "m4a",
        "wav",
        "pkl",
        "pickle",
        "npy",
        "npz",
        "parquet",
    }
)


def new_binary_count(numstat_z: str, skip=None) -> int:
    """`--numstat -z` の出力から、バイナリか読めない拡張子のファイルの数を返す。

    skip(path) が真のファイル（人が確認して中身を SHA256 で固定した例外）は数えない。
    """
    count = 0
    for record in filter(None, numstat_z.split("\0")):
        parts = record.split("\t", 2)
        if len(parts) != 3:
            continue
        added, deleted, path = parts
        if skip is not None and skip(path):
            continue
        ext = path.rsplit(".", 1)[-1].casefold() if "." in path else ""
        if (added, deleted) == ("-", "-") or ext in OPAQUE_EXTENSIONS:
            count += 1
    return count


# 1件の commit で足した行の上限（文字数）。超えたら読まずに止める（人の承認が要る）。
MAX_ADDED_CHARS = 4_000_000
TOO_LARGE_KIND = "大きすぎる中身（読まずに止めた。人の承認が要る）"


def diff_findings(policy: "PublicPolicy", added: str, prefix: str) -> list[str]:
    """足した行の形と、名簿にないメール（会社・組織のドメインも。敵対的レビュー H2）。

    1件で足した行が上限（MAX_ADDED_CHARS）を超えるときは、読まずに人の承認待ちで止める。
    生成物や写しの大きな塊を形で読み切れず、push の時間の上限も守れないため。
    """
    if len(added) > MAX_ADDED_CHARS:
        return [f"{prefix}{TOO_LARGE_KIND}"]
    issues = [
        f"{prefix}{kind}" for kind in shape_findings(added, policy.allow_home_users)
    ]
    if unlisted_mail_found(added, policy):
        issues.append(f"{prefix}名簿にないメールの形")
    return issues


# 名義の検査（足した行の形と読めないファイル）から外すファイルの一覧。人が中身を確かめたものだけ。
# 固定した repo-preflight 側の一覧だけを読む（調べるリポ側の一覧では広げられない）。
# 1行に1ファイル：「SHA256 2つの空白 パス 2つの空白 # 理由」。フォルダ・ワイルドカードは書けない。
# そのコミット（またはステージ）での中身の SHA256 が一致するときだけ外す。中身が変われば、また検査する。
FIXTURE_EXCEPTIONS_FILE = (
    Path(__file__).resolve().parent.parent
    / ".repo-preflight"
    / "identity-fixture-exceptions.txt"
)
_EXCEPTION_LINE_RE = re.compile(
    r"^(?P<sha>[0-9a-f]{64})  (?P<path>[A-Za-z0-9._/-]+)  # (?P<reason>\S.*)$"
)


def parse_fixture_exceptions(text: str) -> dict:
    """例外一覧を読む。形が違う行・フォルダ・ワイルドカード・重複は ValueError（止める）。"""
    entries: dict = {}
    for raw in text.split("\n"):
        line = raw.rstrip("\r")
        if not line.strip() or line.startswith("#"):
            continue
        m = _EXCEPTION_LINE_RE.match(line)
        if not m:
            raise ValueError("fixture_exception_line_invalid")
        path = m.group("path")
        parts = path.split("/")
        if (
            path.endswith("/")
            or path.startswith("/")
            or any(part in ("", ".", "..") for part in parts)
            or path in entries
        ):
            raise ValueError("fixture_exception_path_invalid")
        entries[path] = m.group("sha")
    return entries


@functools.lru_cache(maxsize=None)
def _default_fixture_exceptions() -> tuple:
    try:
        text = FIXTURE_EXCEPTIONS_FILE.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ()
    return tuple(sorted(parse_fixture_exceptions(text).items()))


def load_fixture_exceptions(exceptions=None) -> dict:
    if exceptions is not None:
        return dict(exceptions)
    return dict(_default_fixture_exceptions())


def _blob_sha256(repo: str, spec: str, *, hook: bool = False) -> str | None:
    """`<commit>:<path>` か `:<path>`（索引）の中身の SHA256。読めなければ None（外さない）。"""
    cmd = ["git", "-C", repo, "cat-file", "blob", spec]
    env = None
    if not hook:
        env = dict(os.environ)
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            env.pop(key, None)
    result = subprocess.run(cmd, capture_output=True, env=env)
    if result.returncode:
        return None
    return hashlib.sha256(result.stdout).hexdigest()


def _exception_skipper(repo: str, rev: str, exceptions: dict, *, hook: bool = False):
    """パスが例外一覧にあり、そのコミット（rev が空なら索引）の中身の SHA256 が一致すれば真。"""
    cache: dict = {}

    def skip(path: str) -> bool:
        expected = exceptions.get(path)
        if expected is None:
            return False
        if path not in cache:
            cache[path] = _blob_sha256(repo, f"{rev}:{path}", hook=hook) == expected
        return cache[path]

    return skip


def _added_from_diff(diff: str, skip=None) -> str:
    """unified diff から足した行だけを返す。skip(path) が真のファイルの行は入れない。"""
    out = []
    current_skipped = False
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            current_skipped = False
            continue
        if line.startswith("+++"):
            target = line[4:]
            current_skipped = bool(
                skip is not None and target.startswith("b/") and skip(target[2:])
            )
            continue
        if line.startswith("+") and not current_skipped:
            out.append(line[1:])
    return "\n".join(out)


def _commit_diff(repo, oid, run_git):
    diff = run_git(
        repo,
        "show",
        "--format=",
        "--unified=0",
        "--no-color",
        "--no-ext-diff",
        "--first-parent",
        oid,
    )
    if not isinstance(diff, str):
        return ""
    return diff


def added_lines(repo: str, oid: str, run_git, skip=None) -> str:
    return _added_from_diff(_commit_diff(repo, oid, run_git), skip)


def _diff_target(header):
    """Read a Git +++ target, including quoted UTF-8 bytes. Ambiguity hides the path."""
    if header.startswith('"'):
        if not header.endswith('"'):
            return None
        payload = header[1:-1]
        decoded = bytearray()
        i = 0
        while i < len(payload):
            c = payload[i]
            if c == "\\":
                octal = payload[i + 1 : i + 4]
                if not re.fullmatch(r"[0-3][0-7]{2}", octal):
                    # Other C escapes encode controls, quotes, or backslashes;
                    # none can appear in a displayable path.
                    return None
                decoded.append(int(octal, 8))
                i += 4
            elif 32 <= ord(c) < 127 and c != '"':
                decoded.append(ord(c))
                i += 1
            else:
                return None
        try:
            header = decoded.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            return None
    return header[2:] if header.startswith("b/") else None


def _diff_rows(diff, skip):
    path = number = None
    skipped = False
    for row in io.StringIO(diff):
        row = row.removesuffix("\n")
        if row.startswith("diff --git "):
            path = number = None
            skipped = False
        elif row.startswith("+++"):
            target = row[4:]
            skipped = bool(skip and target.startswith("b/") and skip(target[2:]))
            if number is None and row.startswith("+++ "):
                path = _diff_target(target.removesuffix("\t"))
            elif number is not None:
                number += 1
        elif row.startswith("@@"):
            hunk = re.match(r"^@@ -[0-9]+(?:,[0-9]+)? \+([0-9]+)(?:,[0-9]+)? @@", row)
            number = int(hunk[1]) if hunk else None
        elif number is not None and row.startswith(("+", " ")):
            if row.startswith("+") and not row.startswith("+++") and not skipped:
                yield path, number, row[1:]
            number += 1


def _diagnose_diff(policy, diff, skip, prefix, source, diagnostics, commit=None):
    issues = diff_findings(policy, _added_from_diff(diff, skip), prefix)
    if issues and diagnostics is not None:
        diagnostics.locate(
            [i.removeprefix(prefix) for i in issues],
            source,
            _diff_rows(diff, skip),
            lambda row: diff_findings(policy, row, ""),
            commit=commit,
        )
    return issues


def _diagnose_paths(policy, raw, prefix, diagnostics, commit=None):
    issues = diff_findings(policy, _joined_paths(raw), prefix)
    if issues and diagnostics is not None:
        diagnostics.locate(
            [i.removeprefix(prefix) for i in issues],
            "filename",
            ((p, None, p) for p in raw.split("\0") if p),
            lambda row: diff_findings(policy, row, ""),
            commit=commit,
        )
    return issues


# レビュー3C 高1: 足した・変えた・改名したファイルのパス名（改名先も）。-z で読み、改行で並べ直す。
_PATH_NAME_ARGS = ("--name-only", "-z", "--no-renames", "--diff-filter=ACMRT")


def _joined_paths(out) -> str:
    return "\n".join(filter(None, out.split("\0"))) if isinstance(out, str) else ""


def changed_paths(repo: str, oid: str, run_git) -> str:
    """そのコミットで足した・変えたパス名（改名は新しい名前）を返す。"""
    return _joined_paths(
        run_git(repo, "show", "--format=", *_PATH_NAME_ARGS, "--first-parent", oid)
    )


def _hook_git(repo: str, *args: str) -> str:
    """フックの中の git。GIT_INDEX_FILE はそのまま使う（`commit -a` や一部だけの commit は一時の索引を渡す）。"""
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="surrogateescape",
    ).stdout


def check_public_staged(
    allowed_identities, repo: str, exceptions=None, diagnostics=None
) -> list[str]:
    """pre-commit の中身：これから作る commit の作者・記録者と、ステージした差分の足した行。

    全履歴ラチェットは pre-push と必須チェックで見る（ここは2秒以内に収める）。
    """
    policy = _public_policy(allowed_identities)
    issues = []
    for var, role in (
        ("GIT_AUTHOR_IDENT", "作者"),
        ("GIT_COMMITTER_IDENT", "コミッター"),
    ):
        ident = _hook_git(repo, "var", var).strip()
        m = re.match(r"^(.*?) <([^<>]*)> \d+ [+-]\d{4}$", ident)
        if (
            not m
            or masked_identity_name(m.group(1))
            or not policy.allows(f"{m.group(1)} <{m.group(2)}>", role)
        ):
            issues.append(f"これから作る commit: {role}が公開許可名義と不一致")
            if diagnostics is not None:
                diagnostics.add(
                    "公開許可名義と不一致",
                    "commit_identity",
                    field=_identity_field(
                        policy, m[1] if m else "", m[2] if m else "", role
                    ),
                )
    diff = _hook_git(
        repo,
        "diff",
        "--cached",
        "--unified=0",
        "--no-color",
        "--no-ext-diff",
        "--no-renames",
    )
    skip = _exception_skipper(repo, "", load_fixture_exceptions(exceptions), hook=True)
    issues += _diagnose_diff(
        policy, diff, skip, "ステージした差分に", "staged_diff", diagnostics
    )
    issues += _diagnose_paths(
        policy,
        _hook_git(repo, "diff", "--cached", *_PATH_NAME_ARGS),
        "ステージしたファイル名に",
        diagnostics,
    )
    numstat = _hook_git(
        repo, "diff", "--cached", "--numstat", "-z", "--no-renames", "--diff-filter=AM"
    )
    if new_binary_count(numstat, skip):
        issues.append(f"ステージした差分に{NEW_BINARY_KIND}")
        if diagnostics is not None:
            diagnostics.add(NEW_BINARY_KIND, "binary")
    return issues


GITLEAKS_PINS = (
    Path(__file__).resolve().parent.parent / "references" / "gitleaks-pins.json"
)
GITLEAKS_CONFIG = Path(__file__).resolve().parent.parent / ".gitleaks.toml"


def pinned_gitleaks() -> str:
    """指定された実行ファイル、または PATH で見つけた実行ファイルのハッシュを照合する。"""
    exe = os.environ.get("REPO_PREFLIGHT_GITLEAKS")
    if exe is None:
        exe = shutil.which("gitleaks")
    elif (
        not os.path.isabs(exe) or not os.path.isfile(exe) or not os.access(exe, os.X_OK)
    ):
        raise RuntimeError("gitleaks_missing")
    if exe is None:
        raise RuntimeError("gitleaks_missing")
    exe = os.path.realpath(exe)
    with open(GITLEAKS_PINS, encoding="utf-8") as stream:
        pins = json.load(stream)
    allowed = set(pins["binary_sha256"].values())
    digest = hashlib.sha256()
    with open(exe, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    if digest.hexdigest() not in allowed:
        raise RuntimeError("gitleaks_unpinned")
    return exe


def git_finished(trace: str | Path, subcommand: str) -> bool:
    """GIT_TRACE2_EVENT の記録で、subcommand を実行した git が全部 0 で終わったかを返す。

    黙って失敗した git も、途中で強制終了された git も、終了の記録が無いか 0 でない。
    1つも動いていない・記録を読めないときも False。
    """
    started, codes = set(), {}
    try:
        with open(trace, encoding="utf-8", errors="replace") as stream:
            for line in stream:
                event = json.loads(line)
                if event["event"] == "start" and subcommand in event["argv"]:
                    started.add(event["sid"])
                elif event["event"] == "exit":
                    codes[event["sid"]] = event["code"]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return bool(started) and all(codes.get(sid) == 0 for sid in started)


def _gitleaks(repo: str, args: list[str], subcommand: str = "log") -> bool:
    """gitleaks git を実行する。subcommand は、差分を取り出すために gitleaks が呼ぶ git の命令。"""
    # GIT_ATTR_SOURCE を空の tree にして、検査される側の .gitattributes（-diff・binary）で
    # 差分の本文が「Binary files differ」に置き換わるのを防ぐ。
    empty_tree = _git_bytes(
        repo, ["hash-object", "-t", "tree", "--stdin"], keep_index=False, input=b""
    )
    with tempfile.TemporaryDirectory(prefix="gitleaks-trace-") as directory:
        trace = Path(directory).resolve() / "git.jsonl"
        env = {
            **os.environ,
            "GIT_ATTR_SOURCE": empty_tree.decode("ascii").strip(),
            "GIT_TRACE2_EVENT": str(trace),
        }
        result = subprocess.run(
            [
                pinned_gitleaks(),
                "git",
                *args,
                "--no-banner",
                "--redact",
                "--log-level",
                "error",
                "--config",
                str(GITLEAKS_CONFIG),
                ".",
            ],
            cwd=repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        finished = git_finished(trace, subcommand)
    # gitleaks は呼び出した git が失敗しても終了コード 0 を返す。git が何か言えば stderr に ERR が出るが、
    # 黙って失敗したときと強制終了されたときは何も出ないので、git 自身の終了の記録も見る。
    if result.returncode not in (0, 1) or result.stderr.strip() or not finished:
        raise RuntimeError("gitleaks_error")
    return result.returncode == 0


# gitleaks の git の検査には GIF の中身が届かない（品質判定 #10 の残り）。原因は2つ:
# 1. git の差分は GIF を「Binary files differ」としか出さないので、拡張の本文（コメントなど）が渡らない。
# 2. gitleaks の既定設定（useDefault）の allowlist の paths が .gif の名前を丸ごと外す（文字だけの .gif も見ない）。
#    既定の allowlist は extend では外せない。
# そこで、送る範囲・ステージした差分で足した・変えた GIF（先頭が GIF87a/GIF89a、または名前が .gif）を取り出し、
# 拡張の本文はサブブロックをつないでから、gitleaks stdin（パスの allowlist が掛からない）に同じ設定で渡す。
GIF_MAGIC = (b"GIF87a", b"GIF89a")


def gif_extension_texts(data: bytes) -> list[bytes]:
    """GIF の拡張（コメント・アプリ・プレーンテキストなど）の本文を、サブブロックをつないで返す。

    画素は展開しない。終わりの印の後ろに続くバイトも返す。形が崩れていれば ValueError（止める）。
    """
    if len(data) < 13 or data[:6] not in GIF_MAGIC:
        raise ValueError("gif_unverified")
    offset = 13 + (3 * (2 ** ((data[10] & 7) + 1)) if data[10] & 128 else 0)

    def blocks(start: int) -> tuple[bytes, int]:
        chunks = []
        while start < len(data):
            length = data[start]
            start += 1
            if not length:
                return b"".join(chunks), start
            if start + length > len(data):
                break
            chunks.append(data[start : start + length])
            start += length
        raise ValueError("gif_unverified")

    texts: list[bytes] = []
    while offset < len(data):
        kind = data[offset]
        if kind == 0x3B:
            if offset + 1 < len(data):
                texts.append(data[offset + 1 :])
            return texts
        if kind == 0x21:
            if offset + 2 >= len(data):
                raise ValueError("gif_unverified")
            label = data[offset + 1]
            if label == 0xF9:
                if (
                    offset + 8 > len(data)
                    or data[offset + 2] != 4
                    or data[offset + 7] != 0
                ):
                    raise ValueError("gif_unverified")
                offset += 8
            else:
                payload, offset = blocks(offset + 2)
                texts.append(payload)
            continue
        if kind != 0x2C or offset + 10 >= len(data):
            raise ValueError("gif_unverified")
        packed = data[offset + 9]
        offset += 10 + (3 * (2 ** ((packed & 7) + 1)) if packed & 128 else 0)
        if offset >= len(data):
            raise ValueError("gif_unverified")
        _, offset = blocks(offset + 1)
    raise ValueError("gif_unverified")


def _git_bytes(repo: str, args: list[str], *, keep_index: bool, input=None) -> bytes:
    env = dict(os.environ)
    if not keep_index:
        for key in (
            "GIT_DIR",
            "GIT_WORK_TREE",
            "GIT_COMMON_DIR",
            "GIT_OBJECT_DIRECTORY",
            "GIT_INDEX_FILE",
            "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        ):
            env.pop(key, None)
    return subprocess.run(
        ["git", "--no-replace-objects", "-c", "core.fsmonitor=false", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        input=input,
        env=env,
    ).stdout


def _raw_new_blobs(raw: bytes) -> list[tuple[str, str]]:
    """`--raw -z --no-renames` の出力から（パス, 新しい blob）を取る。コミットの見出しは飛ばす。"""
    tokens = raw.split(b"\0")
    found = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token.startswith(b":") and i + 1 < len(tokens):
            fields = token[1:].split(b" ")
            if len(fields) != 5:
                raise ValueError("gif_blob_list_invalid")
            if fields[4][:1] in (b"A", b"M", b"T") and fields[1] != b"160000":
                found.append(
                    (
                        tokens[i + 1].decode("utf-8", "surrogateescape"),
                        fields[3].decode(),
                    )
                )
            i += 2
            continue
        i += 1
    return found


def _gif_inputs(repo: str, blobs: list[tuple[str, str]], keep_index: bool):
    """GIF（中身の先頭か名前で判定）ごとに、gitleaks へ渡すバイト列を返す。"""
    # 見た印は gitleaks に渡したときだけ付ける。同じ中身が GIF でない名前で先に出ても、
    # 後の `.gif` の名前の分を飛ばさない（中身の判定は oid ごと、名前の判定はパスごと）。
    scanned: set[str] = set()
    not_gif: set[str] = set()
    for path, oid in blobs:
        if oid in scanned:
            continue
        named_gif = path.lower().endswith(".gif")
        if oid in not_gif and not named_gif:
            continue
        data = _git_bytes(repo, ["cat-file", "blob", oid], keep_index=keep_index)
        if data[:6] in GIF_MAGIC:
            scanned.add(oid)
            yield path, b"\n".join(gif_extension_texts(data))
        elif named_gif:
            scanned.add(oid)
            yield path, data
        else:
            not_gif.add(oid)


def _gitleaks_stdin(data: bytes) -> bool:
    result = subprocess.run(
        [
            pinned_gitleaks(),
            "stdin",
            "--no-banner",
            "--redact",
            "--log-level",
            "error",
            "--config",
            str(GITLEAKS_CONFIG),
        ],
        input=data,
        capture_output=True,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError("gitleaks_error")
    return result.returncode == 0


def gif_gitleaks_clean(
    repo: str, blobs: list[tuple[str, str]], keep_index: bool
) -> bool:
    """足した・変えた GIF の拡張の本文を gitleaks で見る。読めない GIF は RuntimeError（止める）。"""
    clean = True
    for _path, data in _gif_inputs(repo, blobs, keep_index):
        if data and not _gitleaks_stdin(data):
            clean = False
    return clean


def range_new_blobs(repo: str, spec: list[str]) -> list[tuple[str, str]]:
    ids = commit_ids(repo, spec, git)
    if not ids:
        return []
    raw = _git_bytes(
        repo,
        [
            "diff-tree",
            "--stdin",
            "-r",
            "-m",
            "--root",
            "--no-renames",
            "--raw",
            "-z",
            "--no-abbrev",
        ],
        keep_index=False,
        input=("\n".join(ids) + "\n").encode(),
    )
    return _raw_new_blobs(raw)


def staged_new_blobs(repo: str) -> list[tuple[str, str]]:
    raw = _git_bytes(
        repo,
        ["diff", "--cached", "--no-renames", "--raw", "-z", "--no-abbrev"],
        keep_index=True,
    )
    return _raw_new_blobs(raw)


def gitleaks_range(repo: str, spec: list[str]) -> bool:
    """送る範囲だけ gitleaks で見る。GIF の拡張の本文も取り出して見る。"""
    # git log は既定でマージコミットの差分を出さない。マージのときだけ入った変更も見る。
    clean = _gitleaks(repo, [f"--log-opts={' '.join(['--remerge-diff', *spec])}"])
    try:
        gif_clean = gif_gitleaks_clean(
            repo, range_new_blobs(repo, spec), keep_index=False
        )
    except ValueError as exc:
        raise RuntimeError(str(exc)) from None
    return clean and gif_clean


def gitleaks_staged(repo: str) -> bool:
    """ステージした差分を gitleaks で見る。gitleaks が無い・固定の版でなければ RuntimeError（止める）。"""
    clean = _gitleaks(repo, ["--staged"], subcommand="diff")
    try:
        gif_clean = gif_gitleaks_clean(repo, staged_new_blobs(repo), keep_index=True)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from None
    return clean and gif_clean


def pre_push_ranges(repo: str, remote: str, stdin_text: str) -> list[list[str]]:
    """pre-push の範囲作りは既存の local_identity_guard.push_ranges_from_stdin をそのまま使う。"""
    return _local_guard().push_ranges_from_stdin(Path(repo), remote, stdin_text)


ZERO_OID = "0" * 40


def check_pushed_tags(
    policy: "PublicPolicy", repo: str, stdin_text: str, diagnostics=None
) -> list[str]:
    """注釈付きタグの作者（tagger）と本文を見る（敵対的レビュー H7）。値は出さない。"""
    issues = []
    for line in stdin_text.splitlines():
        fields = line.split()
        if len(fields) != 4 or fields[1] == ZERO_OID:
            continue
        local_sha = fields[1]
        kind = _hook_git(repo, "cat-file", "-t", local_sha).strip()
        seen = set()
        while kind == "tag" and local_sha not in seen:
            seen.add(local_sha)
            raw = _hook_git(repo, "cat-file", "tag", local_sha)
            header, _, body = raw.partition("\n\n")
            where = (
                f"タグ {local_sha[:8]}"
                if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", local_sha)
                else "タグ"
            )
            tagger = re.search(r"^tagger (.*?) <([^<>]*)> \d+ [+-]\d{4}$", header, re.M)
            if (
                not tagger
                or masked_identity_name(tagger.group(1))
                or f"{tagger.group(1)} <{tagger.group(2)}>" not in policy
            ):
                issues.append(f"{where}: タグの作者が公開許可名義と不一致")
                if diagnostics is not None:
                    diagnostics.add(
                        "公開許可名義と不一致", "tag_identity", field="tagger.identity"
                    )
            issues += _text_issues(policy, body, where, "tag_message", diagnostics)
            target = re.search(r"^object ([0-9a-f]{40,64})$", header, re.M)
            if not target:
                issues.append(f"{where}: タグの中身が読めない")
                if diagnostics is not None:
                    diagnostics.add("タグの中身が読めない", "tag_object")
                break
            local_sha = target.group(1)
            kind = _hook_git(repo, "cat-file", "-t", local_sha).strip()
    return issues


def check_new_roots(repo: str, ranges: list[list[str]]) -> list[str]:
    """別の履歴（相手に無い根の commit）を送ろうとしたら止める（敵対的レビュー H8）。

    相手が空のとき（初回の push）だけ、根が1つなら通す。
    """
    initial_roots: set[str] = set()
    issues = []
    for rng in ranges:
        roots = set(_hook_git(repo, "rev-list", "--max-parents=0", *rng).split())
        initial = len(rng) == 1 and ".." not in rng[0]
        if initial:
            initial_roots |= roots
        elif roots:
            issues.append("相手に無い根の commit（別の履歴）を送ろうとしている")
    if len(initial_roots) > 1:
        issues.append("初回の push に根の commit が複数ある（別の履歴が混ざっている）")
    return issues


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    import argparse

    ap = argparse.ArgumentParser(description="名義と本文の検査")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--range", help="例: origin/main..HEAD")
    ap.add_argument("--message-file", help="commit-msg 用")
    ap.add_argument(
        "--pr-event", help="GITHUB_EVENT_PATH のJSON（PR本文・題名・コメント）"
    )
    ap.add_argument(
        "--public",
        action="store_true",
        help="非公開policyを使わず、許可名義の一覧と形だけで判定する（pre-push とCIの共通入口）",
    )
    ap.add_argument(
        "--allowed-identities",
        help="--public の一覧file（既定: 固定した repo-preflight に同梱の一覧。リポ側の一覧は読まない）",
    )
    ap.add_argument(
        "--pre-push",
        action="store_true",
        help="--public で、pre-push の標準入力から範囲を作る",
    )
    ap.add_argument(
        "--remote", default="origin", help="--pre-push の送り先（フックの $1）"
    )
    ap.add_argument(
        "--staged",
        action="store_true",
        help="--public で、pre-commit 用にこれから作る commit の名義とステージした差分（gitleaks 込み）を見る",
    )
    ap.add_argument(
        "--gitleaks",
        action="store_true",
        help="--range の範囲を gitleaks だけで見る（足した・変えた GIF の拡張の本文を含む。CI の入口）",
    )
    ns = ap.parse_args(argv)
    if not (ns.message_file or ns.range or ns.pr_event or ns.pre_push or ns.staged):
        ap.error("検査対象を指定してください")
    if ns.gitleaks:
        if not ns.range:
            ap.error("--gitleaks は --range と使ってください")
        return gitleaks_main(ns.repo, ns.range)
    if ns.public:
        return public_main(ns)
    if ns.pre_push or ns.staged or ns.allowed_identities:
        ap.error(
            "--pre-push・--staged・--allowed-identities は --public と使ってください"
        )
    try:
        pol = load_policy()
    except (OSError, UnicodeError, ValueError, TypeError, re.error):
        print('{"status": "tool_error", "reason": "private_patterns_invalid"}')
        return 2
    try:
        issues: list[str] = []
        diagnostics = Diagnostics(pol)
        if ns.message_file:
            with open(ns.message_file, encoding="utf-8") as stream:
                issues += _text_issues(
                    pol, stream.read(), "コミット文", "commit_message", diagnostics
                )
        if ns.range:
            issues += check_range(pol, ns.repo, ns.range, diagnostics=diagnostics)
        if ns.pr_event:
            ev = json.load(open(ns.pr_event, encoding="utf-8"))
            pr = ev.get("pull_request") or ev.get("issue") or {}
            issues += _text_issues(
                pol,
                (pr.get("title") or "") + "\n" + (pr.get("body") or ""),
                "PR本文",
                "pr_text",
                diagnostics,
            )
            if ev.get("comment"):
                issues += _text_issues(
                    pol,
                    ev["comment"].get("body") or "",
                    "コメント",
                    "comment",
                    diagnostics,
                )
    except (
        OSError,
        UnicodeError,
        ValueError,
        TypeError,
        AttributeError,
        subprocess.SubprocessError,
    ):
        print('{"status": "tool_error", "reason": "identity_input_unavailable"}')
        return 2
    return _report(issues, diagnostics)


# PR 題名・見出しの日本語境界。github-ops-skills の pr-japanese-gate の判定をそのまま移した。
_JAPANESE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
_ATX = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+(.+?)\s*$", re.MULTILINE)
_SETEXT = re.compile(
    r"^[ \t]{0,3}(.+?)[ \t]*\n[ \t]{0,3}(?:=+|-+)[ \t]*$", re.MULTILINE
)
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_MD_LINK = re.compile(r"!?\[[^\]]*\]\(")


def _rendered_text(source: str) -> str:
    visible = []
    fence_char, fence_length = None, 0
    for line in source.split("\n"):
        if fence_char:
            if re.fullmatch(
                rf"[ \t]{{0,3}}{re.escape(fence_char)}{{{fence_length},}}[ \t]*", line
            ):
                fence_char = None
            continue
        indent = len(line) - len(line.lstrip(" \t"))
        opening = _FENCE.match(line) if indent <= 3 else None
        if opening:
            fence_char, fence_length = opening.group(1)[0], len(opening.group(1))
            continue
        visible.append(line)
    return _HTML_COMMENT.sub("", "\n".join(visible))


def japanese_findings(title: str, body: str) -> list[str]:
    """題名に日本語、本文に日本語の見出し、英語だけの見出しなし。見出しの値は返さない。"""
    rendered_body, visible_title = _rendered_text(body), _rendered_text(title)
    atx = _ATX.findall(rendered_body)
    headings = atx + _SETEXT.findall(rendered_body)
    errors = []
    if _MD_LINK.search(visible_title):
        errors.append("PR題名にMarkdownリンクがある")
    if not _JAPANESE.search(visible_title):
        errors.append("PR題名に日本語がない")
    if any(_MD_LINK.search(h) for h in headings):
        errors.append("見出しにMarkdownリンクがある")
    if not any(_JAPANESE.search(h) for h in atx):
        errors.append("PR本文に日本語の見出しがない")
    if any(re.search(r"[A-Za-z]", h) and not _JAPANESE.search(h) for h in headings):
        errors.append("英語だけの見出しがある")
    return errors


_DEPENDABOT_LOGIN = "dependabot[bot]"
_DEPENDABOT_AUTHOR = (
    "dependabot[bot]",
    "49699333+dependabot[bot]@users.noreply.github.com",
)
_GITHUB_COMMITTER = ("GitHub", "noreply@github.com")
_COMMIT_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def _is_dependabot(actor) -> bool:
    return (
        isinstance(actor, dict)
        and actor.get("type") == "Bot"
        and actor.get("login") == _DEPENDABOT_LOGIN
    )


def _dependabot_only_pr(event: dict, pr: dict, repo: str | None) -> bool:
    if (
        not repo
        or not _is_dependabot(pr.get("user"))
        or not _is_dependabot(event.get("sender"))
    ):
        return False
    base = (pr.get("base") or {}).get("sha")
    head = (pr.get("head") or {}).get("sha")
    if not all(
        isinstance(sha, str) and _COMMIT_SHA.fullmatch(sha) for sha in (base, head)
    ):
        return False
    try:
        commits = list(raw_commits(repo, [f"{base}..{head}"], git))
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return bool(commits) and all(
        (author, author_email) == _DEPENDABOT_AUTHOR
        and (committer, committer_email) == _GITHUB_COMMITTER
        for _, author, author_email, committer, committer_email, _ in commits
    )


def _pr_japanese(path: str, repo: str | None = None) -> list[str]:
    with open(path, encoding="utf-8") as stream:
        event = json.load(stream)
    pr = event.get("pull_request")
    if not pr or _dependabot_only_pr(event, pr, repo):
        return []
    findings = japanese_findings(pr.get("title") or "", pr.get("body") or "")
    return [f"PR本文: {e}" for e in findings]


def _pr_texts(path: str) -> list[tuple[str, str]]:
    with open(path, encoding="utf-8") as stream:
        ev = json.load(stream)
    pr = ev.get("pull_request") or ev.get("issue") or {}
    texts = [("PR本文", (pr.get("title") or "") + "\n" + (pr.get("body") or ""))]
    if ev.get("comment"):
        texts.append(("コメント", ev["comment"].get("body") or ""))
    return texts


def _report(issues: list[str], diagnostics=None) -> int:
    for i in issues:
        print("失敗:", i, file=sys.stderr)
    report = {"status": "fail" if issues else "pass", "issue_count": len(issues)}
    if issues and diagnostics is not None:
        report.update(diagnostics.as_report())
        for finding in diagnostics.findings:
            loc = finding["path"] or ""
            source = finding["source"]
            if not loc and source in {"filename", "staged_diff", "commit_diff"}:
                loc = "ファイル名は非表示"
            if finding["line"] is not None:
                loc += (":" if loc else "行 ") + str(finding["line"])
            elif source.endswith("_unlocated") or source in {"secret_scan", "binary"}:
                loc = "行を特定できません"
            print(
                "修正箇所:",
                *filter(
                    None,
                    (
                        finding["kind"],
                        finding["source"],
                        finding["commit"],
                        loc,
                        finding["field"],
                        finding["rule"],
                    ),
                ),
                file=sys.stderr,
            )
        if diagnostics.truncated:
            print("修正箇所: 上限のため詳細の一部を省略", file=sys.stderr)
    print(
        json.dumps(
            report,
            ensure_ascii=False,
        )
    )
    return 1 if issues else 0


def public_main(ns) -> int:
    """pre-push フックと必須チェックが呼ぶ1つの入口。判定の中身は check_public_*。"""
    try:
        policy = load_public_policy(ns.allowed_identities, ns.repo)
    except (OSError, UnicodeError, ValueError, TypeError):
        print('{"status": "tool_error", "reason": "public_policy_invalid"}')
        return 2
    try:
        issues: list[str] = []
        diagnostics = Diagnostics(policy)
        if ns.message_file:
            with open(ns.message_file, encoding="utf-8") as stream:
                issues += _text_issues(
                    policy, stream.read(), "コミット文", "commit_message", diagnostics
                )
        if ns.range:
            issues += check_public_range(
                policy, ns.repo, ns.range, diffs=True, diagnostics=diagnostics
            )
        if ns.pre_push:
            stdin_text = sys.stdin.read()
            ranges = pre_push_ranges(ns.repo, ns.remote, stdin_text)
            for rng in ranges:
                issues += check_public_range(
                    policy, ns.repo, rng, diffs=True, diagnostics=diagnostics
                )
                if not gitleaks_range(ns.repo, rng):
                    issues.append("送る範囲に秘密情報の形（gitleaks）")
                    diagnostics.add("秘密情報の形（gitleaks）", "secret_scan")
            issues += check_pushed_tags(policy, ns.repo, stdin_text, diagnostics)
            roots = check_new_roots(ns.repo, ranges)
            issues += roots
            for issue in roots:
                diagnostics.add(issue, "push_history")
        if ns.staged:
            issues += check_public_staged(policy, ns.repo, diagnostics=diagnostics)
            if not gitleaks_staged(ns.repo):
                issues.append("ステージした差分に秘密情報の形（gitleaks）")
                diagnostics.add("秘密情報の形（gitleaks）", "secret_scan")
        if ns.pr_event:
            for where, text in _pr_texts(ns.pr_event):
                issues += _text_issues(policy, text, where, "pr_text", diagnostics)
            japanese = _pr_japanese(ns.pr_event, ns.repo)
            issues += japanese
            for issue in japanese:
                diagnostics.add(issue.removeprefix("PR本文: "), "pr_text")
    except (
        OSError,
        UnicodeError,
        ValueError,
        TypeError,
        AttributeError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as exc:
        if str(exc) == "gitleaks_unpinned":
            print(
                "失敗: gitleaks が固定した版（references/gitleaks-pins.json）と一致しないので止めます",
                file=sys.stderr,
            )
        _explain_tool_error(exc)
        print('{"status": "tool_error", "reason": "identity_input_unavailable"}')
        return 2
    return _report(issues, diagnostics)


def _explain_tool_error(exc: BaseException) -> None:
    if str(exc) == "gitleaks_missing":
        print(
            "失敗: gitleaks が無いので止めます（入れてから commit してください）",
            file=sys.stderr,
        )
    if str(exc) == "gif_unverified":
        print(
            "失敗: GIF の形が崩れていて拡張の本文を読めないので止めます",
            file=sys.stderr,
        )


def gitleaks_main(repo: str, rng: str) -> int:
    """CI の入口。範囲の差分と、足した・変えた GIF の拡張の本文を gitleaks で見る。"""
    try:
        clean = gitleaks_range(repo, [rng])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        if str(exc) == "gitleaks_unpinned":
            print(
                "失敗: gitleaks が固定した版（references/gitleaks-pins.json）と一致しないので止めます",
                file=sys.stderr,
            )
        _explain_tool_error(exc)
        print('{"status": "tool_error", "reason": "secret_scan_unavailable"}')
        return 2
    return _report([] if clean else ["範囲に秘密情報の形（gitleaks）"])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
