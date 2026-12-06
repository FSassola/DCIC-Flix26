import os

from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv())

MONGO_URI: str = os.environ["MONGO_URI"]
MONGO_DB: str = os.environ["MONGO_DB"]
RABBITMQ_URL: str = os.environ["RABBITMQ_URL"]
