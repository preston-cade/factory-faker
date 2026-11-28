FROM python:3.12-slim
WORKDIR /app
# Dependencies
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
# Package build files & code
COPY pyproject.toml ./
COPY src/ ./src/
# Install package
RUN pip install --no-cache-dir .
# Execute
CMD ["python", "-m", "factory_faker"]