# -*- coding: utf-8 -*-
"""多 provider AI 调用客户端。

支持 DashScope (qwen) / DeepSeek 两个 provider。
提供：optimize_words, deep_analyze, suggest_word_sentiments, tag_comments
"""
import json
import re
import time
from typing import List, Dict, Any

import config

# ---------- 工具函数 ----------

def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?\s*', '', text)
        text = re.sub(r'\s*```$', '', text)
    return text.strip()


def _safe_json(text: str) -> Dict[str, Any]:
    text = _strip_fences(text)
    try:
        return json.loads(text)
    except Exception:
        return {'error': 'JSON 解析失败', 'raw': text}


def _anonymize_comments(comments: List[Dict]) -> List[Dict]:
    out = []
    for c in comments:
        text = str(c.get('content') or '').strip()
        if text:
            out.append({
                'content': text,
                'like_count': int(c.get('like_count') or 0),
            })
    return out


def _sample_comments(comments: List[Dict], max_chars: int = 6000, sort_by_likes: bool = False) -> str:
    pool = _anonymize_comments(comments)
    if sort_by_likes:
        pool = sorted(pool, key=lambda c: c.get('like_count', 0), reverse=True)
    lines = []
    total = 0
    for idx, c in enumerate(pool):
        line = '%d. %s' % (idx + 1, c['content'])
        if total + len(line) > max_chars:
            break
        lines.append(line)
        total += len(line) + 1
    return '\n'.join(lines)


# ---------- Provider 调用 ----------

def _call_dashscope(system_prompt: str, user_prompt: str, model: str = None) -> str:
    """调用 DashScope / 通义千问文本模型。"""
    from dashscope import Generation

    if not config.DASHSCOPE_API_KEY:
        raise RuntimeError('未配置 DASHSCOPE_API_KEY，请在 backend/.env 中设置')

    model = model or config.AI_MODEL
    messages = [
        {'role': 'system', 'content': system_prompt},
        {'role': 'user', 'content': user_prompt},
    ]
    response = Generation.call(
        model=model,
        messages=messages,
        api_key=config.DASHSCOPE_API_KEY,
        result_format='message',
    )
    if response.status_code != 200:
        raise RuntimeError('DashScope 请求失败：%s' % response.message)
    choices = response.output.choices
    if not choices:
        raise RuntimeError('DashScope 返回为空')
    content = choices[0].message.content
    if isinstance(content, list):
        content = ' '.join(str(x) for x in content)
    return content


def _call_deepseek(system_prompt: str, user_prompt: str, model: str = None, max_tokens: int = 4096) -> str:
    """调用 DeepSeek API（兼容 OpenAI SDK）。"""
    from openai import OpenAI

    if not config.DEEPSEEK_API_KEY:
        raise RuntimeError('未配置 DEEPSEEK_API_KEY，请在 backend/.env 中设置')

    model = model or config.DEEPSEEK_MODEL
    client = OpenAI(
        api_key=config.DEEPSEEK_API_KEY,
        base_url=config.DEEPSEEK_BASE_URL,
    )
    response = client.chat.completions.create(
        model=model,
        messages=[
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_prompt},
        ],
        temperature=0.1,
        max_tokens=max_tokens,
    )
    content = response.choices[0].message.content
    return content or ''


def call_ai(system_prompt: str, user_prompt: str, provider: str = None, model: str = None, **kwargs) -> str:
    """统一 AI 调用入口。provider 可选: dashscope | deepseek，默认 .env 配置。

    额外 kwargs（如 max_tokens）透传给底层 provider 调用。
    """
    provider = provider or config.AI_PROVIDER
    if provider == 'deepseek':
        return _call_deepseek(system_prompt, user_prompt, model=model, **kwargs)
    else:
        return _call_dashscope(system_prompt, user_prompt, model=model, **kwargs)


# ---------- AI 分词优化 ----------

OPTIMIZE_SYSTEM_PROMPT = (
    '你是一名游戏舆情分析助手，擅长从玩家评论中提取有意义的业务关键词。'
    '输出必须是 JSON，不要包含任何解释性文字。'
)


def optimize_words(comments: List[Dict], top_words, top_n: int = 30,
                   provider: str = None, model: str = None) -> Dict[str, Any]:
    if not comments:
        return {'optimized_words': [], 'removed_words': [], 'merged_words': []}

    sample_text = _sample_comments(comments, max_chars=8000, sort_by_likes=True)

    user_prompt = (
        '请阅读以下玩家评论原文，提取出现频率高、具有业务分析价值的词或短语。\n\n'
        '要求：\n'
        '1. 忽略无区分度的泛化词（如"玩家"、"游戏"、"这个"、"觉得"等）。\n'
        '2. 合并同义词或变体（如"退坑"、"弃坑"统一为"退游"）。\n'
        '3. 保留能反映玩家痛点、诉求或游戏特色的具体短语（如"重氪玩家"、"公会bug"、"扭蛋"、"白嫖"）。\n'
        '4. 输出最多 %d 个最有价值的关键词/短语，count 为估算出现次数。\n\n'
        '评论原文：\n\n'
        '%s\n\n'
        '输出格式（仅 JSON，不要解释）：\n'
        '{\n'
        '  "optimized_words": [{"word": "重氪玩家", "count": 12, "category": "玩家分层"}, ...],\n'
        '  "removed_words": ["玩家", "游戏", ...],\n'
        '  "merged_words": [{"from": ["退坑", "弃坑"], "to": "退游"}, ...]\n'
        '}'
    ) % (top_n, sample_text)

    try:
        text = call_ai(OPTIMIZE_SYSTEM_PROMPT, user_prompt, provider=provider, model=model)
        result = _safe_json(text)
        if 'optimized_words' not in result:
            return {'error': '模型未返回 optimized_words', 'raw': text}
        return result
    except Exception as e:
        return {'error': str(e)}


# ---------- AI 词情感建议 ----------

SENTIMENT_SYSTEM_PROMPT = (
    '你是一名游戏舆情分析助手，擅长判断玩家评论中词汇的情感倾向。'
    '输出必须是 JSON，不要包含任何解释性文字。'
)


def suggest_word_sentiments(words: List[str], comments: List[Dict],
                            provider: str = None, model: str = None) -> Dict[str, Any]:
    if not words:
        return {'labels': {}}

    sample_text = _sample_comments(comments, max_chars=8000, sort_by_likes=True)
    word_list = '、'.join(words[:60])

    user_prompt = (
        '请结合以下玩家评论上下文，判断这些词在评论区中最常见的情感倾向。\n\n'
        '待标注词汇：%s\n\n'
        '评论上下文：\n\n%s\n\n'
        '规则：\n'
        '1. 明显表达赞美、支持、满意的词 -> positive。\n'
        '2. 明显表达批评、抱怨、失望、愤怒的词 -> negative。\n'
        '3. 中性描述、无明显情感或既可褒也可贬的词 -> neutral。\n'
        '4. 无法判断的词可以不输出。\n\n'
        '输出格式（仅 JSON，不要解释）：\n'
        '{\n'
        '  "labels": {"退游": "negative", "白嫖": "neutral", "太棒了": "positive"}\n'
        '}'
    ) % (word_list, sample_text)

    try:
        text = call_ai(SENTIMENT_SYSTEM_PROMPT, user_prompt, provider=provider, model=model)
        result = _safe_json(text)
        if 'labels' not in result:
            return {'error': '模型未返回 labels', 'raw': text}
        valid = {'positive', 'negative', 'neutral'}
        labels = {k: v for k, v in result['labels'].items() if v in valid}
        return {'labels': labels}
    except Exception as e:
        return {'error': str(e)}


# ---------- AI 深度分析 ----------

ANALYZE_SYSTEM_PROMPT = (
    '你是一名资深游戏运营分析师，擅长从玩家评论中提炼情感、主题和可落地的改进建议。'
    '输出必须是 JSON，不要包含任何解释性文字。'
)


def deep_analyze(comments: List[Dict], article_title: str = '', sample_size: int = 100,
                 provider: str = None, model: str = None) -> Dict[str, Any]:
    if not comments:
        return {'summary': '', 'sentiment': {'positive': 0, 'neutral': 0, 'negative': 0},
                'themes': [], 'suggestions': []}

    sorted_comments = sorted(comments, key=lambda c: c.get('like_count', 0), reverse=True)
    sample = sorted_comments[:sample_size]
    sample_text = _sample_comments(sample, max_chars=8000, sort_by_likes=False)

    user_prompt = (
        '文章标题：%s\n'
        '共抓取 %d 条玩家评论，下面是按点赞数排序的前 %d 条代表性评论：\n\n'
        '%s\n\n'
        '请对评论进行深度分析并返回 JSON：\n'
        '{\n'
        '  "summary": "用 2-3 句话总结玩家整体情绪和核心诉求",\n'
        '  "sentiment": {"positive": 正面占比整数, "neutral": 中性占比整数, "negative": 负面占比整数},\n'
        '  "themes": [{\n'
        '    "name": "主题名称，如 抽卡/氪金/bug/活动/版本更新",\n'
        '    "count": 提及次数估算,\n'
        '    "quotes": ["1-2条代表性原话"]\n'
        '  }, ...],\n'
        '  "suggestions": ["针对运营/策划的具体改进建议", ...]\n'
        '}\n'
        'sentiment 三项之和应为 100，themes 不超过 6 个，suggestions 不超过 5 条。'
    ) % (article_title or '无标题', len(comments), len(sample), sample_text)

    try:
        text = call_ai(ANALYZE_SYSTEM_PROMPT, user_prompt, provider=provider, model=model)
        result = _safe_json(text)
        if 'summary' not in result or 'themes' not in result:
            return {'error': '模型未返回预期字段', 'raw': text}
        return result
    except Exception as e:
        return {'error': str(e)}


# ---------- AI 逐条评论标注 ----------

TAG_SYSTEM_PROMPT = (
    '你是一名资深游戏社区运营，专注于分析玩家在游戏公告/活动下的评论。'
    '你需要为每条评论标注情感倾向和主题分类。'
    '输出必须是 JSON，不要包含任何解释性文字。'
)

# 预设主题候选词（通用游戏场景）
DEFAULT_THEME_CANDIDATES = [
    '抽卡', '氪金', 'bug', '闪退', '活动', '版本更新',
    '公会', 'PVP', '福利', '平衡性', '养成', '其他',
]


def tag_comments(comments: List[Dict], provider: str = None, model: str = None,
                 theme_candidates: List[str] = None) -> Dict[str, Any]:
    """用大模型为每条评论标注情感（sentiment）和主题（themes）。

    超过 BATCH_SIZE 条评论时分批发送，每批保持独立 idx 偏移。

    返回: {
        "results": [{"idx": 0, "sentiment": "negative", "themes": ["抽卡"]}, ...],
        "batches": 2,
        "total": 350
    }
    """
    if not comments:
        return {'results': [], 'batches': 0, 'total': 0}

    candidates = theme_candidates or DEFAULT_THEME_CANDIDATES
    theme_list = '、'.join(candidates)

    BATCH_SIZE = 100
    all_results = []
    total = len(comments)
    batches = (total + BATCH_SIZE - 1) // BATCH_SIZE

    for batch_idx in range(batches):
        start = batch_idx * BATCH_SIZE
        batch = comments[start:start + BATCH_SIZE]

        # 构造编号评论列表
        comment_lines = []
        for i, c in enumerate(batch):
            text = str(c.get('content') or '').strip()
            if text:
                comment_lines.append('%d. %s' % (start + i + 1, text))

        user_prompt = (
            '请为以下 %d 条玩家评论逐条标注情感和主题。\n\n'
            '情感 (sentiment)：\n'
            '- positive: 正面/开心/满意/赞美/期待/喜欢\n'
            '- neutral: 中性/客观/询问/无明确情绪\n'
            '- negative: 负面/抱怨/愤怒/失望/批评/退游威胁\n'
            '注意：带脏话、威胁退游、明显不满即使在陈述事实也应标为 negative。\n\n'
            '主题 (themes)：从 [%s] 中选 0-2 个最相关的。若评论与任何主题都不相关，用空数组 []。\n\n'
            '评论列表：\n\n'
            '%s\n\n'
            '输出格式（仅纯 JSON，不要 markdown 代码块标记）：\n'
            '{\n'
            '  "results": [\n'
            '    {"idx": %d, "sentiment": "negative", "themes": ["抽卡", "氪金"]},\n'
            '    {"idx": %d, "sentiment": "neutral", "themes": []}\n'
            '  ]\n'
            '}'
        ) % (len(batch), theme_list, '\n'.join(comment_lines), start + 1, start + 2)

        try:
            text = call_ai(TAG_SYSTEM_PROMPT, user_prompt, provider=provider, model=model, max_tokens=16384)
            result = _safe_json(text)
            if 'results' not in result:
                all_results.append({'error': '批次 %d 未返回 results' % (batch_idx + 1), 'raw': text})
                continue

            # 确保 idx 连续性，过滤无效条目
            for r in result['results']:
                if not isinstance(r, dict):
                    continue
                idx = r.get('idx')
                sentiment = r.get('sentiment', '')
                themes = r.get('themes') or []
                if idx is None or sentiment not in ('positive', 'neutral', 'negative'):
                    continue
                all_results.append({
                    'idx': int(idx) - 1,  # 转 0-based
                    'sentiment': sentiment,
                    'themes': themes if isinstance(themes, list) else [],
                })

        except Exception as e:
            all_results.append({'error': '批次 %d 异常：%s' % (batch_idx + 1, str(e))})

        if batch_idx < batches - 1:
            time.sleep(0.5)  # 批次间短暂间隔

    return {'results': all_results, 'batches': batches, 'total': total}
