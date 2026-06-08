import requests

# 接口地址
UPLOAD_URL = "http://114.242.31.29:8089/api/upload" 
# 内网:"http://192.168.88.253:8089/api/upload"

# 全局计数器：记录总共上传成功多少次
upload_success_count = 0

# 固定 key
UPLOAD_KEY = "20fc22c7f77b965ea8aaa6dab50347aa"

def upload_data(records, logger=None):
    """
    上传数据到接口（爬一次传一次）
    返回：(success: bool, upload_success_count: int)
    """
    if logger is None:
        from core.logger import app as logger
    global upload_success_count

    # 无数据直接返回
    if not records:
        logger.info("跳过(无数据)")
        return False, upload_success_count

    try:
        # 包装格式
        payload = {"key": UPLOAD_KEY, "value": records}

        # 标准 POST JSON 请求
        response = requests.post(
            url=UPLOAD_URL,
            json=payload,  # 自动转 JSON + 自动加请求头
            timeout=30
        )

        # 打印接口返回
        response_text = response.text

        # 检查接口返回状态
        if response.status_code == 200:
            upload_success_count += 1
            logger.info(f"成功({len(records)}条)|[上传响应]{response_text}")
            return True, upload_success_count
        else:
            logger.error(f"上传失败(状态码:{response.status_code})|[上传响应]{response_text}")
            return False, upload_success_count

    except Exception as e:
        logger.error(f"上传异常({str(e)})")
        return False, upload_success_count
