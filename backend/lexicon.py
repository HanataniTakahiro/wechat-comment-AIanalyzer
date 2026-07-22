# -*- coding: utf-8 -*-
"""词库管理模块。

词库是前后端统一的词源，包含：
- 自定义分词短语（让 jieba 把业务词当作整体）
- 情感词（positive / negative / neutral）
- 停用词（高频但无分析价值的词）

数据持久化到 backend/lexicon.json，Flask 启动时加载到内存。
"""
import json
import os
import threading
from datetime import datetime, timezone
from typing import List, Dict, Optional

LEXICON_PATH = os.path.join(os.path.dirname(__file__), 'lexicon.json')
_lexicon_cache: List[Dict] = []
_lock = threading.Lock()


# 种子数据：从项目原有硬编码列表迁移而来
# 情感词
SEED_POSITIVE = [
    '好','棒','赞','优秀','精彩','完美','喜欢','爱','支持','点赞','厉害','牛','强','给力',
    '感谢','谢谢','感恩','满意','开心','高兴','太棒了','很好','真棒','出色','卓越','经典',
    '精美','感动','暖心','温馨','幸福','美好','漂亮','可爱','酷','期待','希望','祝福','恭喜',
    '致敬','佩服','崇拜','羡慕','正能量','积极','乐观','进步','发展','成功','胜利','突破',
    '专业','敬业','负责','认真','用心','努力','奋斗','坚持','创新','创意','独特','新颖','非凡',
    '良心','真诚','真实','可靠','可信','放心','安心','贴心','温暖','受益匪浅','学到了','值得',
    '加油','继续','不错','推荐','分享','收藏','转发','关注','订阅',
]

SEED_NEGATIVE = [
    '差','烂','垃圾','废物','讨厌','恨','反感','失望','糟糕','差劲','无语','无奈','郁闷','烦躁',
    '生气','愤怒','可恶','恶心','难看','假','骗','欺骗','虚假','虚伪','坑','坑人','黑心','无良',
    '恶劣','无聊','乏味','平庸','一般','过时','落伍','老套','陈旧','失败','困难','痛苦','难受',
    '负面','消极','悲观','阴暗','失误','错误','缺陷','不足','缺点','短板','问题','标题党','肤浅',
    '敷衍','浪费','太监','水军','洗地','托','注水','标题',
]

# 自定义业务短语（jieba 分词增强）
SEED_CUSTOM = [
    '重氪玩家','氪金玩家','白嫖玩家','平民玩家','萌新玩家',
    '公会bug','公会功能','公会战','公会会长',
    '扭蛋','抽卡','保底','魔法书','小白龙','蝴蝶弓',
    '退游','弃坑','合区','合服','周年庆',
]

# 前端额外停用词（公众号评论区常见但无分析价值）
SEED_FRONT_STOPWORDS = [
    '文章','作者','这篇','评论','留言','点赞','支持','哈哈哈','哈哈',
    '内容','观点','数据','分析',
]


def _now() -> str:
    """返回 ISO 格式 UTC 时间字符串。"""
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _make_entry(word: str,
                sentiment: Optional[str] = None,
                category: Optional[str] = None,
                is_stopword: bool = False,
                enabled: bool = True,
                source: str = 'manual') -> Dict:
    """构造一条标准化词库记录。"""
    now = _now()
    return {
        'word': word,
        'sentiment': sentiment,          # positive / negative / neutral / null
        'category': category,
        'is_stopword': bool(is_stopword),
        'enabled': bool(enabled),
        'source': source,
        'created_at': now,
        'updated_at': now,
    }


def _read_lines(path: str) -> List[str]:
    """读取文本文件，忽略空行和 # 注释行。"""
    out = []
    if not os.path.exists(path):
        return out
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            w = line.split('#')[0].strip()
            if w:
                out.append(w)
    return out


def _build_seed() -> List[Dict]:
    """从项目原有硬编码列表和停用词文件生成种子词库。"""
    entries: Dict[str, Dict] = {}

    for w in SEED_POSITIVE:
        entries[w] = _make_entry(w, sentiment='positive', source='seed')

    for w in SEED_NEGATIVE:
        entries[w] = _make_entry(w, sentiment='negative', source='seed')

    for w in SEED_CUSTOM:
        if w not in entries:
            entries[w] = _make_entry(w, category='业务短语', source='seed')

    # 通用停用词
    for w in _read_lines(os.path.join(os.path.dirname(__file__), 'stopwords.txt')):
        if w in entries:
            entries[w]['is_stopword'] = True
            entries[w]['updated_at'] = _now()
        else:
            entries[w] = _make_entry(w, is_stopword=True, source='seed')

    # 业务停用词
    for w in _read_lines(os.path.join(os.path.dirname(__file__), 'business_stopwords.txt')):
        if w in entries:
            entries[w]['is_stopword'] = True
            entries[w]['updated_at'] = _now()
        else:
            entries[w] = _make_entry(w, is_stopword=True, source='seed')

    # 前端额外停用词
    for w in SEED_FRONT_STOPWORDS:
        if w in entries:
            entries[w]['is_stopword'] = True
            entries[w]['updated_at'] = _now()
        else:
            entries[w] = _make_entry(w, is_stopword=True, source='seed')

    return list(entries.values())


def _save(entries: List[Dict]) -> None:
    """内部保存：写文件并刷新内存缓存（调用方需已持有锁）。"""
    global _lexicon_cache
    # 确保是列表且每个条目包含必要字段
    clean = []
    for e in entries:
        if not isinstance(e, dict) or not e.get('word'):
            continue
        clean.append(e)
    with open(LEXICON_PATH, 'w', encoding='utf-8') as f:
        json.dump(clean, f, ensure_ascii=False, indent=2)
    _lexicon_cache = clean


def _load_unsafe(force: bool = False) -> List[Dict]:
    """无锁加载词库；调用方必须已持有 _lock。"""
    global _lexicon_cache
    if _lexicon_cache and not force:
        return _lexicon_cache

    if not os.path.exists(LEXICON_PATH):
        seed = _build_seed()
        _save(seed)
        return _lexicon_cache

    try:
        with open(LEXICON_PATH, 'r', encoding='utf-8') as f:
            entries = json.load(f)
    except Exception:
        # 文件损坏时回退到种子
        entries = _build_seed()
        _save(entries)

    if not isinstance(entries, list):
        entries = []
    _lexicon_cache = entries
    return _lexicon_cache


def load_lexicon(force: bool = False) -> List[Dict]:
    """加载词库；如果本地文件不存在则生成种子词库。"""
    with _lock:
        return _load_unsafe(force=force)


def save_lexicon(entries: List[Dict]) -> List[Dict]:
    """全量保存词库并刷新缓存。"""
    with _lock:
        _save(entries)
        return _lexicon_cache


def get_lexicon(force: bool = False) -> List[Dict]:
    """返回完整词库列表。"""
    return load_lexicon(force=force)


def get_enabled_custom_words() -> List[str]:
    """返回启用且非停用词的自定义词列表，供 jieba.add_word 使用。"""
    return [
        e['word'] for e in load_lexicon()
        if e.get('enabled') and not e.get('is_stopword')
    ]


def get_enabled_stopwords() -> set:
    """返回启用的停用词集合。"""
    return {
        e['word'] for e in load_lexicon()
        if e.get('enabled') and e.get('is_stopword')
    }


def batch_update(entries: List[Dict], source: str = 'manual') -> List[Dict]:
    """批量增量更新词库。

    - 已存在的词：只更新传入的字段（sentiment/category/is_stopword/enabled），保留原 created_at。
    - 不存在的词：新增记录。
    - 返回更新后的完整词库。
    """
    with _lock:
        current = {e['word']: e for e in _load_unsafe()}
        now = _now()

        for item in entries:
            if not isinstance(item, dict):
                continue
            word = str(item.get('word') or '').strip()
            if not word:
                continue

            existing = current.get(word)
            if existing:
                for k in ['sentiment', 'category', 'is_stopword', 'enabled']:
                    if k in item:
                        existing[k] = item[k]
                existing['updated_at'] = now
                existing['source'] = item.get('source', source)
            else:
                current[word] = _make_entry(
                    word,
                    sentiment=item.get('sentiment'),
                    category=item.get('category'),
                    is_stopword=item.get('is_stopword', False),
                    enabled=item.get('enabled', True),
                    source=item.get('source', source),
                )

        out = list(current.values())
        _save(out)
        return out


def delete_words(words: List[str]) -> List[Dict]:
    """从词库中删除指定词，返回更新后的完整词库。"""
    with _lock:
        current = {e['word']: e for e in _load_unsafe()}
        for w in words:
            current.pop(w, None)
        out = list(current.values())
        _save(out)
        return out
