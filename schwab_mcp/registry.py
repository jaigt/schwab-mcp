"""Account registry: the friendly-name layer over Schwab's account model.

Schwab gives each account a three-part identity:
  * hashValue     -> required in every account-scoped API path (opaque, secret)
  * accountNumber -> the real number (human, but not friendly)
  * nickName      -> friendly label, from get_user_preferences

This registry joins those once at startup and resolves a user/Claude-supplied
selector (nickname, last digits, or "all") to account hashes. Hashes are kept
internal and never returned to the caller.
"""

import logging

from .client import manager

log = logging.getLogger("schwab_mcp.registry")


class AccountRegistry:
    def __init__(self) -> None:
        self._accounts = None  # list[dict] once loaded

    def load(self, force: bool = False) -> None:
        if self._accounts is not None and not force:
            return

        numbers = manager.call("get_account_numbers") or []
        prefs = manager.call("get_user_preferences") or {}
        pref_by_number = {
            a.get("accountNumber"): a for a in prefs.get("accounts", [])
        }

        accounts = []
        for entry in numbers:
            number = entry.get("accountNumber")
            pref = pref_by_number.get(number, {})
            display = pref.get("displayAcctId") or number or ""
            accounts.append(
                {
                    "account_number": number,
                    "hash": entry.get("hashValue"),
                    "nickname": pref.get("nickName") or "",
                    "last_digits": display[-3:],
                    "is_primary": bool(pref.get("primaryAccount")),
                    "account_type": pref.get("type"),
                }
            )
        self._accounts = accounts
        log.info("Loaded %d account(s) into registry", len(accounts))

    def all(self) -> list:
        self.load()
        return list(self._accounts)

    def primary(self) -> dict:
        self.load()
        for account in self._accounts:
            if account["is_primary"]:
                return account
        return self._accounts[0]

    def label(self, account: dict) -> str:
        nickname = account.get("nickname")
        digits = account.get("last_digits", "")
        return f"{nickname} (…{digits})" if nickname else f"…{digits}"

    def label_for(self, account_number: str) -> str:
        self.load()
        for account in self._accounts:
            if account["account_number"] == account_number:
                return self.label(account)
        return f"…{(account_number or '')[-3:]}"

    def options_str(self) -> str:
        self.load()
        return ", ".join(
            f"{a['nickname'] or '(no nickname)'} [{a['last_digits']}]"
            for a in self._accounts
        )

    def resolve(self, selector) -> list:
        """Resolve a selector to a list of account dicts.

        Selector may be None / "all" (every account), a nickname substring, or
        trailing account-number digits. Raises ValueError with the valid options
        if nothing matches.
        """
        self.load()

        if selector is None or str(selector).strip().lower() in ("all", ""):
            return list(self._accounts)

        needle = str(selector).strip().lower()
        matches = []
        for account in self._accounts:
            number = (account["account_number"] or "").lower()
            nickname = account["nickname"].lower()
            if needle.isdigit() and number.endswith(needle):
                matches.append(account)
            elif nickname and needle in nickname:
                matches.append(account)

        # Dedupe preserving order (a selector could match on both criteria).
        seen = set()
        unique = []
        for account in matches:
            if account["hash"] not in seen:
                seen.add(account["hash"])
                unique.append(account)

        if not unique:
            raise ValueError(
                f"No account matches '{selector}'. Available: {self.options_str()}"
            )
        return unique


registry = AccountRegistry()
