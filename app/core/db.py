"""Database configuration independent of the web layer."""
import os
from functools import lru_cache
from sqlalchemy import URL, create_engine


def database_url():
    return URL.create('postgresql+psycopg', username=os.environ.get('DB_USER','grp_app'),
        password=os.environ.get('DB_PASSWORD'), host=os.environ.get('DB_HOST','localhost'),
        port=int(os.environ.get('DB_PORT','5433')), database=os.environ.get('DB_NAME','grp'))


@lru_cache(maxsize=1)
def engine():
    return create_engine(database_url(), pool_pre_ping=True, connect_args={'connect_timeout': 5})
