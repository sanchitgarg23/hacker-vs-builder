FROM python:3.13-slim
COPY requirements.txt /requirements.txt
RUN pip install --no-cache-dir --disable-pip-version-check -r /requirements.txt playwright==1.66.1
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/browsers
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends libatomic1 \
 && playwright install --with-deps --only-shell chromium && rm -rf /var/lib/apt/lists/* && chmod -R a+rX /browsers
WORKDIR /work
