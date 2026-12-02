"""Проверка победителя. Пересчитать может любой.

Победитель = int(sha256(f"{block_id}:{room_id}"), 16) % 4
block_id — ID первого блока PRIZM выше блока, где подтвердилась 4-я ставка.
Номер — позиция ставки в списке, отсортированном по (высота блока, ID транзакции как число).

Запуск: python proverka.py <block_id> <room_id>
"""
import hashlib
import sys


def winner_index(block_id: str, room_id: int, players: int = 4) -> int:
    h = hashlib.sha256(f"{block_id}:{room_id}".encode()).hexdigest()
    return int(h, 16) % players


def order(bets):
    """bets: список (height, tx). Возвращает отсортированный список."""
    return sorted(bets, key=lambda b: (int(b[0]), int(b[1])))


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    block, room = sys.argv[1], int(sys.argv[2])
    i = winner_index(block, room)
    print(f"Остаток от деления: {i} → победил игрок №{i + 1} из 4")
    print("Игроки пронумерованы по порядку ставок (высота блока, ID транзакции) — как в боте.")
