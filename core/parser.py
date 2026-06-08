"""解析新版探索页 fXqlme 接口响应
新版探索页只有一个接口 batchexecute?rpcids=fXqlme，所有数据都在里面。
响应结构:
    )]}'
    1803
    [["wrb.fr","fXqlme","[[[\"\",[[item...],[item...]]]]]",null,null,null,"generic"]]
提取后的数据结构:
    ["", [topSearches列表], [risingSearches列表]]
    - topSearches: 每项 ["关键词", 搜索量, 涨幅]
    - risingSearches: 每项 ["关键词", 搜索量, 涨幅(可为负)]
"""
import json

def parse(text):
    """从 fXqlme 响应中提取 topSearches 和 risingSearches"""
    if not text:
        return None

    # 去掉 Google 特有的前缀 )]}'
    content = text.replace(")]}'", "").strip()

    # 定位数据标记
    marker = '[["wrb.fr","fXqlme",'
    idx = content.find(marker)
    if idx == -1:
        return None

    # 提取标记后的 JSON 字符串（在第一对引号之间）
    search_start = idx + len(marker)
    i = search_start
    start = end = -1

    while i < len(content):
        if content[i] == '\\':
            i += 2
            continue
        if content[i] == '"':
            if start == -1:
                start = i + 1
            else:
                end = i
                break
        i += 1

    if start == -1 or end == -1:
        return None

    data_str = content[start:end]
    if len(data_str) < 50:
        return None

    # 解析 JSON
    try:
        layer1 = json.loads(data_str)
    except json.JSONDecodeError:
        try:
            layer1 = json.loads(data_str.replace('\\"', '"'))
        except json.JSONDecodeError:
            return None

    if not isinstance(layer1, list) or not layer1:
        return None

    # 层层剥开: layer1 = [[["", [topSearches], [risingSearches]]]]
    try:
        inner = layer1[0][0]
        # inner = ["", [topSearches], [risingSearches]]
        return {
            "risingSearches": inner[1] if isinstance(inner[1], list) else [],
            "topSearches": inner[2] if isinstance(inner[2], list) else [],
        }
    except (IndexError, TypeError):
        return None
