FROM python:3.10-slim-bullseye

ENV PYTHONFAULTHANDLER=1 \
  PYTHONUNBUFFERED=1 \
  PYTHONDONTWRITEBYTECODE=1 \
  PYTHONHASHSEED=random \
  PIP_NO_CACHE_DIR=off \
  PIP_DISABLE_PIP_VERSION_CHECK=on \
  PIP_DEFAULT_TIMEOUT=100
ARG BUILD
ENV BUILD ${BUILD}
# ARG REQUIREMENTS_FILE=requirements.txt

WORKDIR /app

# Typical Linux desktop user has ID 1000
RUN groupadd -g 1000 www && useradd -u 1000 -ms /bin/bash -g www www

# Install container dependencies for Django stack
RUN apt-get update && \
    apt-get install -y \
     binutils \
     libpq-dev \
     build-essential \
     netcat-openbsd \
     libcairo2 \
     libpango-1.0-0 \
     libpangocairo-1.0-0 \
     libgdk-pixbuf2.0-0 \
     libffi-dev \
     shared-mime-info \
     gettext \
     nano # A text edit

# Install dependencies
# RUN mkdir requirements/
# COPY $REQUIREMENTS_FILE $REQUIREMENTS_FILE

COPY . .
RUN pip install -e '.[dev]'

# In a more optimized scenario, we would only copy in the requirements file,
# so we don't have to rebuild all Python requirements everytime a file changes.
COPY --chown=www:www . .

# Translate the project: We don't use translations
# RUN django-admin compilemessages

# Run the entrypoint
ENTRYPOINT ["./docker-entrypoint.sh"]

# We're gonna listen on port 8000 by default (expecting for instance an Nginx proxy)
EXPOSE 8000

# This is the default command that the entrypoint will simply run if it's not in development mode
CMD ["python manage.py runserver"]
