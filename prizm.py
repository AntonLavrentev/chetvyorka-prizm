"""Клиент API ноды PRIZM (формат NXT: /prizm?requestType=...).
Имена методов и полей сверить на живой ноде — уточнить."""
import hashlib

import aiohttp

from prizm_sign import public_key, sign

NQT = 100  # 1 PRIZM = 100 NQT


class PrizmError(Exception):
    pass


def account_id(pk: bytes) -> str:
    """ID счёта PRIZM из публичного ключа (как в NXT): первые 8 байт sha256, little-endian."""
    return str(int.from_bytes(hashlib.sha256(pk).digest()[:8], "little"))


class Prizm:
    def __init__(self, node: str):
        # Несколько нод через запятую: первая — основная, остальные — запасные
        self.nodes = [n.strip().rstrip("/") for n in node.split(",") if n.strip()]
        self.i = 0
        self._s = None

    @property
    def node(self):
        return self.nodes[self.i]

    async def _req(self, post=False, **params):
        if self._s is None:
            self._s = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20))
        if post:  # перевод — только через основную ноду, без перебора
            return await self._one(self.nodes[0], True, params)
        last = None
        for k in range(len(self.nodes)):
            n = self.nodes[(self.i + k) % len(self.nodes)]
            try:
                d = await self._one(n, False, params)
                self.i = (self.i + k) % len(self.nodes)
                return d
            except PrizmError:
                raise
            except Exception as e:  # нода не ответила — следующая
                last = e
        raise last

    async def _one(self, node, post, params):
        url = node + "/prizm"
        if post:
            resp = await self._s.post(url, data=params)
        else:
            resp = await self._s.get(url, params=params)
        async with resp:
            d = await resp.json(content_type=None)
        if isinstance(d, dict) and "errorCode" in d:
            raise PrizmError(d.get("errorDescription", "ошибка ноды"))
        return d

    async def close(self):
        if self._s:
            await self._s.close()

    async def height(self) -> int:
        d = await self._req(requestType="getBlockchainStatus")
        return int(d["numberOfBlocks"]) - 1

    async def block_id(self, height: int) -> str:
        d = await self._req(requestType="getBlock", height=height)
        return str(d["block"])

    async def balance_nqt(self, account: str) -> int:
        d = await self._req(requestType="getAccount", account=account)
        return int(d.get("balanceNQT", 0))

    async def incoming(self, account: str, confirmations: int) -> list[dict]:
        """Последние платежи на счёт. Возвращает словари:
        tx, sender, amount_nqt, message, height."""
        d = await self._req(requestType="getBlockchainTransactions", account=account,
                            type=0, numberOfConfirmations=confirmations,
                            firstIndex=0, lastIndex=199)
        out = []
        for t in d.get("transactions", []):
            if t.get("recipientRS") != account:
                continue
            att = t.get("attachment") or {}
            msg = att.get("message", "") if att.get("messageIsText", True) else ""
            out.append({
                "tx": str(t["transaction"]),
                "sender": t["senderRS"],
                "amount_nqt": int(t["amountNQT"]),
                "message": (msg or "").strip(),
                "height": int(t["height"]),
            })
        return out

    async def account(self, account: str) -> dict:
        return await self._req(requestType="getAccount", account=account)

    async def send(self, recipient: str, amount_nqt: int, secret: str, fee_nqt: int, message: str = "") -> str:
        """Перевод с подписью на сервере бота. Секретная фраза в ноду не уходит:
        1) нода собирает неподписанный перевод по публичному ключу,
        2) бот подписывает его у себя, 3) нода получает готовую транзакцию."""
        pk = public_key(secret).hex()
        u = await self._req(post=True, requestType="sendMoney", publicKey=pk, recipient=recipient,
                            amountNQT=amount_nqt, feeNQT=fee_nqt, deadline=60, broadcast="false")
        raw = bytearray(bytes.fromhex(u["unsignedTransactionBytes"]))
        if raw[8:40].hex() != pk or raw[96:160] != bytes(64):
            raise PrizmError("неожиданный формат транзакции — перевод не подписан")
        raw[96:160] = sign(bytes(raw), secret)
        d = await self._req(post=True, requestType="broadcastTransaction", transactionBytes=bytes(raw).hex())
        return str(d["transaction"])
