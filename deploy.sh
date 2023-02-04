#!/bin/bash

# This deploy script is a bit tightly coupled to how the current deployment
# looks

# We use virtualenvwrapper (assumed to already be installed and available)
# It's possible to not use this and just enable the virtualenv directly

VIRTUALENVWRAPPER_PYTHON=/usr/bin/python3
source `which virtualenvwrapper.sh`

# This is disabled for some reason
# set -e

# Enable the virtualenv
workon venv

# Pull the latest main branch
cd ~
cd git
git pull origin main

# Install the app and its dependencies in the virtualenv
pip install -e .

# Run database migrations
python manage.py migrate

# Builds SCSS etc
python manage.py compress

# Build translations
python manage.py compilemessages

# Put static assets in their served location (where nginx serves /static)
python manage.py collectstatic --no-input
# It seems to work to also have this AFTER collectstatic, yet unknown what the correct order is
python manage.py compress

# Ensure that the cache table in postgres exists
python manage.py createcachetable

# Remove old cache stuff
python manage.py dukop_clear_cache

# Tell UWSGI to reload
touch ~/reload

# Update privileges for www-data in case there are new tables
echo "Ensuring privileges for www-data"
echo 'GRANT CONNECT ON DATABASE dukop to "www-data"; GRANT ALL ON ALL TABLES IN SCHEMA public TO "www-data"; GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO "www-data"; ALTER DEFAULT PRIVILEGES GRANT ALL ON TABLES TO "www-data"; ALTER DEFAULT PRIVILEGES GRANT ALL ON SEQUENCES TO "www-data";' | psql
