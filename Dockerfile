# MATLAB to Python, checked: Hugging Face Docker Space (also runs anywhere Docker does).
#
#   docker build -t matlab-migrator .
#   docker run --rm -p 7860:7860 -e MISTRAL_API_KEY=... matlab-migrator
#
# Octave comes from Debian (no MATLAB licence needed). The app runs as uid 1000 (required by
# Spaces) with the seccomp sandbox required: a run that can't be sandboxed is refused.
FROM python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends octave libseccomp2 \
 && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 user
WORKDIR /home/user/app

COPY requirements.txt .
RUN pip install -r requirements.txt

# Root-owned: the code under test (uid 1000) can't rewrite the app it runs in (review finding).
COPY . .

USER user
ENV HOME=/home/user \
    MM_REQUIRE_SANDBOX=1 \
    MM_HOST=0.0.0.0 \
    MM_PORT=7860
EXPOSE 7860

# Exec form: Python is PID 1 and makes itself non-dumpable, so no process holds the API key in
# a readable /proc/<pid>/environ. Recorded examples replay; other scripts run live.
CMD ["python", "-m", "app", "--replay", "app/recordings"]
