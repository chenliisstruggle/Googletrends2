def parse_to_standard(data, geo, date, gprop):
    """
    将原始数据转为标准入库格式
    """
    # 全球显示为ALL
    if geo == "Worldwide":
        geo = "ALL"

    records = []

    # 解析飙升（前50个）
    for idx, item in enumerate(data.get("risingSearches", []), 1):
        query, change_percent, search_volume_index = item
        records.append({
            "geo": geo,
            "date": date,
            "gprop": gprop,
            "type": "risingSearches",
            "rank": idx,
            "keyword": query,
            "search_volume_index": search_volume_index,
            "change_percent(%)": change_percent,
            "source_id": 27,
        })

    # 解析热搜（后50个）
    for idx, item in enumerate(data.get("topSearches", []), 1):
        query, search_volume_index, change_percent = item
        records.append({
            "geo": geo,
            "date": date,
            "gprop": gprop,
            "type": "topSearches",
            "rank": idx,
            "keyword": query,
            "search_volume_index": search_volume_index,
            "change_percent(%)": change_percent,
            "source_id": 27,
        })

    return records
