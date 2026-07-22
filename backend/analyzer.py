# -*- coding: utf-8 -*-
"""评论分词与词频统计（Phase 3：词库驱动）。"""
import os
import re
from collections import Counter

import lexicon

STOPWORD_PATH = os.path.join(os.path.dirname(__file__), 'stopwords.txt')
BUSINESS_STOPWORD_PATH = os.path.join(os.path.dirname(__file__), 'business_stopwords.txt')
TOKEN_RE = re.compile(r'^[一-龥A-Za-z0-9]{2,}$')


def _load_stopwords(path):
    words = set()
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            for line in f:
                w = line.strip()
                if w:
                    words.add(w)
    return words


STOPWORDS = _load_stopwords(STOPWORD_PATH)
BUSINESS_STOPWORDS = _load_stopwords(BUSINESS_STOPWORD_PATH)


def word_frequency(comments, top_n=60):
    try:
        import jieba
    except Exception as e:
        raise RuntimeError('jieba 未安装，请先执行：pip install jieba') from e

    # 从用户词库加载启用的自定义词与停用词
    custom_words = lexicon.get_enabled_custom_words()
    user_stopwords = lexicon.get_enabled_stopwords()

    for w in custom_words:
        jieba.add_word(w, freq=1000)

    counter = Counter()
    for c in comments:
        text = c.get('content') or ''
        for w in jieba.lcut_for_search(text):
            w = w.strip()
            if len(w) < 2:
                continue
            # 通用停用词 + 业务停用词 + 用户词库停用词
            if w in STOPWORDS or w in BUSINESS_STOPWORDS or w in user_stopwords:
                continue
            if not TOKEN_RE.match(w):
                continue
            counter[w] += 1
    return [{'word': w, 'count': n} for w, n in counter.most_common(top_n)]
