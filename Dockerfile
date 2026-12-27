FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PORT=8080 \
    TZ=Asia/Shanghai

# CD2 走的 gRPC 依赖；版本与生成 proto 代码时一致，避免 runtime 校验报错
RUN pip install --no-cache-dir grpcio==1.86.1 protobuf==7.37.1

WORKDIR /app
COPY app.py /app/app.py
COPY page.html /app/page.html
COPY transfer.py /app/transfer.py
COPY clouddrive_pb2.py /app/clouddrive_pb2.py
COPY clouddrive_pb2_grpc.py /app/clouddrive_pb2_grpc.py

EXPOSE 8080
CMD ["python", "app.py"]
