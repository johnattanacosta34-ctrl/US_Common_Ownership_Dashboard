import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

# Load the DATABASE_URL variable from the .env file
load_dotenv()
database_url = os.getenv("DATABASE_URL")

if not database_url:
    raise ValueError("DATABASE_URL not found. Check your .env file.")

engine = create_engine(database_url)

with engine.connect() as connection:
    result = connection.execute(text("SELECT version();"))
    print("Connection successful!")
    print(result.scalar())