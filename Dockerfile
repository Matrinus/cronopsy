FROM python:3.12-alpine
WORKDIR /w
COPY src /w/src
COPY pyproject.toml README.md /w/
RUN pip install --no-cache-dir .
ENTRYPOINT ["cronopsy"]