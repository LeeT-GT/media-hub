FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PORT=8080 \
    TZ=Asia/Shanghai \
    PAGE_PATH=/web/page.html

# CD2 走的 gRPC 依赖；版本与生成 proto 代码时一致，避免 runtime 校验报错
RUN pip install --no-cache-dir grpcio==1.86.1 protobuf==7.37.1

WORKDIR /app
# app/ 只放后端 Python 源码
COPY app/ /app/
# 前端单文件页面单独放 /web
COPY web/ /web/

EXPOSE 8080
CMD ["python", "app.py"]
