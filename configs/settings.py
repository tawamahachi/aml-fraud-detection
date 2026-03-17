from pydantic_settings import BaseSettings
from typing import Optional
import os
from dotenv import load_dotenv

load_dotenv()

class Settings(BaseSettings):
    """Application settings"""
    
    # App settings
    APP_NAME: str = os.getenv("APP_NAME", "AML Fraud Detection — Zimbabwe")
    ENV: str = os.getenv("ENV", "development")
    DEBUG: bool = os.getenv("DEBUG", "True") == "True"
    
    # Database
    DB_HOST: str = os.getenv("DB_HOST", "localhost")
    DB_PORT: int = int(os.getenv("DB_PORT", 5432))
    DB_NAME: str = os.getenv("DB_NAME", "aml_fraud_db")
    DB_USER: str = os.getenv("DB_USER", "aml_user")
    DB_PASSWORD: str = os.getenv("DB_PASSWORD", "password")
    
    # Redis
    REDIS_HOST: str = os.getenv("REDIS_HOST", "localhost")
    REDIS_PORT: int = int(os.getenv("REDIS_PORT", 6379))
    REDIS_DB: int = int(os.getenv("REDIS_DB", 0))
    
    # ML Model Configuration
    ISOLATION_FOREST_CONTAMINATION: float = float(os.getenv("ISOLATION_FOREST_CONTAMINATION", 0.05))
    ISOLATION_FOREST_N_ESTIMATORS: int = int(os.getenv("ISOLATION_FOREST_N_ESTIMATORS", 200))
    LIGHTGBM_LEARNING_RATE: float = float(os.getenv("LIGHTGBM_LEARNING_RATE", 0.1))
    FRAUD_THRESHOLD_HIGH: float = float(os.getenv("FRAUD_THRESHOLD_HIGH", 0.8))
    FRAUD_THRESHOLD_MEDIUM: float = float(os.getenv("FRAUD_THRESHOLD_MEDIUM", 0.5))

    # Live-tunable screening thresholds
    LGB_FRAUD_THRESHOLD: float = float(os.getenv("LGB_FRAUD_THRESHOLD", 0.15))
    ISO_ANOMALY_THRESHOLD: float = float(os.getenv("ISO_ANOMALY_THRESHOLD", 0.3))
    COOLDOWN_DAYS: int = int(os.getenv("COOLDOWN_DAYS", 30))

    # Sanctions
    SANCTIONS_MATCH_THRESHOLD: int = int(os.getenv("SANCTIONS_MATCH_THRESHOLD", 85))
    FUZZY_MATCH_THRESHOLD: int = int(os.getenv("FUZZY_MATCH_THRESHOLD", 80))
    
    # API
    API_HOST: str = os.getenv("API_HOST", "0.0.0.0")
    API_PORT: int = int(os.getenv("API_PORT", 8000))
    
    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_FILE: str = os.getenv("LOG_FILE", "logs/aml_system.log")
    
    @property
    def database_url(self) -> str:
        """Construct database URL"""
        return f"postgresql://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
    
    @property
    def redis_url(self) -> str:
        """Construct Redis URL"""
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    class Config:
        env_file = ".env"
        case_sensitive = True

# Create global settings instance
settings = Settings()