"""
Поиск подходящего мема по текстовому запросу.

Индекс (data/index.json) — это словарь id -> {text, caption, ocr, image_url, link}.
Текст каждого мема = подпись + распознанный OCR-текст + хэштеги.

Ранжирование: запрос разбиваем на токены, для каждого ищем лучшее нечёткое
совпадение среди токенов мема (rapidfuzz). Это терпимо к окончаниям слов
('дедлайн' ~ 'дедлайны') и опечаткам.
"""

import json
import random
import re
from pathlib import Path

from rapidfuzz import fuzz

INDEX_PATH = Path(__file__).parent / "data" / "index.json"

# Короткие служебные слова, которые только шумят в поиске
STOPWORDS = {
    "и", "в", "во", "не", "что", "он", "на", "я", "с", "со", "как", "а", "то",
    "все", "она", "так", "его", "но", "да", "ты", "к", "у", "же", "вы", "за",
    "бы", "по", "только", "ее", "мне", "было", "вот", "от", "меня", "о", "из",
    "ему", "теперь", "когда", "даже", "ну", "вдруг", "ли", "если", "уже", "или",
    "ни", "быть", "был", "до", "вас", "нибудь", "уж", "вам", "ведь", "там",
    "потом", "себя", "ничего", "ей", "может", "они", "тут", "где", "есть",
    "надо", "ней", "для", "мы", "тебя", "их", "чем", "была", "сам", "чтоб",
    "без", "будто", "чего", "раз", "тоже", "себе", "под", "будет", "ж", "тогда",
    "кто", "этот", "того", "потому", "этого", "какой", "совсем", "ним", "здесь",
    "этом", "один", "почти", "мой", "тем", "чтобы", "нее", "сейчас", "были",
    "куда", "зачем", "всех", "никогда", "можно", "при", "наконец", "два", "об",
    "другой", "хоть", "после", "над", "больше", "тот", "через", "эти", "нас",
    "про", "всего", "них", "какая", "много", "разве", "три", "эту", "моя",
    "впрочем", "хорошо", "свою", "этой", "перед", "иногда", "лучше", "чуть",
    "том", "нельзя", "такой", "им", "более", "всегда", "конечно", "всю", "между",
    "the", "a", "an", "to", "of", "in", "is", "it", "you", "i", "and", "for",
    "on", "my", "me", "this", "that", "with", "do", "u",
}

_TOKEN_RE = re.compile(r"[a-zа-яё0-9]+")


def normalize(text: str) -> str:
    return text.lower().replace("ё", "е")


def tokenize(text: str, keep_stop: bool = False) -> list:
    toks = _TOKEN_RE.findall(normalize(text))
    if keep_stop:
        return toks
    return [t for t in toks if len(t) >= 3 and t not in STOPWORDS]


class MemeSearch:
    def __init__(self, index_path: Path = INDEX_PATH):
        self.index_path = Path(index_path)
        self.memes = []
        self._mtime = None
        self.reload()

    def reload(self):
        if not self.index_path.exists():
            self.memes = []
            return
        data = json.loads(self.index_path.read_text("utf-8"))
        self.memes = []
        for v in data.values():
            v = dict(v)
            v["_tokens"] = tokenize(v.get("text", ""))
            v["_norm"] = normalize(v.get("text", ""))
            self.memes.append(v)
        self._mtime = self.index_path.stat().st_mtime

    def maybe_reload(self):
        """Подхватить обновлённый индекс, если build_index дописал новые мемы."""
        if self.index_path.exists() and self.index_path.stat().st_mtime != self._mtime:
            self.reload()

    def _score(self, query_tokens: list, meme: dict) -> float:
        if not meme["_tokens"]:
            return 0.0
        total = 0.0
        for qt in query_tokens:
            best = 0.0
            # точное вхождение как подстроки текста — сильный сигнал
            if qt in meme["_norm"]:
                best = 100.0
            else:
                for mt in meme["_tokens"]:
                    # совпадение по началу слова ловит окончания (дедлайн/дедлайны)
                    if mt.startswith(qt) or qt.startswith(mt):
                        best = max(best, 92.0)
                    else:
                        r = fuzz.ratio(qt, mt)
                        if r > best:
                            best = r
            if best >= 80:
                # длинные слова важнее коротких
                total += (best / 100.0) * (1.0 + len(qt) / 10.0)
        # лёгкий бонус за долю совпавших слов запроса
        return total

    def search(self, query: str, top_k: int = 5):
        query_tokens = tokenize(query)
        if not query_tokens:
            return []
        scored = []
        for meme in self.memes:
            s = self._score(query_tokens, meme)
            if s > 0:
                scored.append((s, meme))
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[:top_k]

    def best(self, query: str):
        results = self.search(query, top_k=1)
        return results[0] if results else None

    def random_meme(self, _seed=None):
        if not self.memes:
            return None
        rng = random.Random(_seed)
        return rng.choice(self.memes)


if __name__ == "__main__":
    import sys

    ms = MemeSearch()
    print(f"Мемов в индексе: {len(ms.memes)}")
    q = " ".join(sys.argv[1:]) or "дедлайн работа"
    print(f"\nЗапрос: {q!r}")
    for score, m in ms.search(q):
        print(f"  [{score:.2f}] id={m['id']} {m['link']}")
        print(f"        {m['text'][:90]!r}")
