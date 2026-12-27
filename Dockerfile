FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PORT=8080 \
    TZ=Asia/Shanghai

# CD2 走的 gRPC 依赖；版本与生成 proto 代码时一致，避免 runtime 校验报错
RUN pip install --no-cache-dir grpcio==1.86.1 protobuf==7.37.1

WORKDIR /app
# 源码统一放在 app/ 目录，整目录拷进 /app（app.py 与 page.html 必须同目录）
COPY app/ /app/

EXPOSE 8080
CMD ["python", "app.py"]
