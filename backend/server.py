from fastapi import FastAPI, APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field
from typing import List, Optional
import uuid
from datetime import datetime, timedelta
import jwt
import bcrypt
from enum import Enum

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Create the main app without a prefix
app = FastAPI()

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

# JWT Configuration
JWT_SECRET = "vows_and_wishes_secret_key_2025"
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = 24

# Security
security = HTTPBearer()

# Service Categories
class ServiceCategory(str, Enum):
    VENUE = "venues"
    CATERING = "catering"
    DECORATION = "decoration"
    PHOTOGRAPHY = "photography"
    MAKEUP = "makeup"
    DJ = "dj"
    TRANSPORT = "transport"
    GIFTS = "gifts"

# Models
class User(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    email: str
    phone: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)

class UserRegister(BaseModel):
    name: str
    email: str
    password: str
    phone: Optional[str] = None

class UserLogin(BaseModel):
    email: str
    password: str

class Service(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    category: ServiceCategory
    description: str
    price_range: str
    location: str
    rating: float = 4.0
    image_url: str
    contact_phone: str
    contact_email: str
    availability: bool = True
    created_at: datetime = Field(default_factory=datetime.utcnow)

class SearchFilters(BaseModel):
    category: Optional[ServiceCategory] = None
    location: Optional[str] = None
    min_price: Optional[int] = None
    max_price: Optional[int] = None

# Helper Functions
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))

def create_jwt_token(user_id: str) -> str:
    payload = {
        "user_id": user_id,
        "exp": datetime.utcnow() + timedelta(hours=JWT_EXPIRATION_HOURS)
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = payload.get("user_id")
        if user_id is None:
            raise HTTPException(status_code=401, detail="Invalid token")
        
        user = await db.users.find_one({"id": user_id})
        if user is None:
            raise HTTPException(status_code=401, detail="User not found")
        
        return User(**user)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")

# Authentication Routes
@api_router.post("/register")
async def register_user(user_data: UserRegister):
    # Check if user already exists
    existing_user = await db.users.find_one({"email": user_data.email})
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    # Create new user
    user_dict = user_data.dict()
    user_dict["password"] = hash_password(user_data.password)
    user_obj = User(**{k: v for k, v in user_dict.items() if k != "password"})
    
    # Save to database
    await db.users.insert_one({**user_obj.dict(), "password": user_dict["password"]})
    
    # Create token
    token = create_jwt_token(user_obj.id)
    
    return {"user": user_obj, "token": token, "message": "Registration successful"}

@api_router.post("/login")
async def login_user(login_data: UserLogin):
    # Find user
    user_record = await db.users.find_one({"email": login_data.email})
    if not user_record:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    # Verify password
    if not verify_password(login_data.password, user_record["password"]):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    # Create token
    user_obj = User(**{k: v for k, v in user_record.items() if k != "password"})
    token = create_jwt_token(user_obj.id)
    
    return {"user": user_obj, "token": token, "message": "Login successful"}

@api_router.get("/profile")
async def get_profile(current_user: User = Depends(get_current_user)):
    return current_user

# Service Routes
@api_router.get("/services", response_model=List[Service])
async def get_services(
    category: Optional[ServiceCategory] = None,
    location: Optional[str] = None,
    search: Optional[str] = None
):
    query = {"availability": True}
    
    if category:
        query["category"] = category
    
    if location:
        query["location"] = {"$regex": location, "$options": "i"}
    
    if search:
        query["$or"] = [
            {"name": {"$regex": search, "$options": "i"}},
            {"description": {"$regex": search, "$options": "i"}}
        ]
    
    services = await db.services.find(query).to_list(100)
    return [Service(**service) for service in services]

@api_router.get("/service-categories")
async def get_service_categories():
    return [{"value": category.value, "label": category.value.replace("_", " ").title()} for category in ServiceCategory]

# Initialize sample data
@api_router.post("/init-data")
async def initialize_sample_data():
    # Check if data already exists
    existing_services = await db.services.count_documents({})
    if existing_services > 0:
        return {"message": "Sample data already exists"}
    
    sample_services = [
        {
            "name": "Royal Palace Banquet Hall",
            "category": "venues",
            "description": "Elegant banquet hall perfect for weddings with capacity for 500 guests",
            "price_range": "$5000 - $15000",
            "location": "Downtown",
            "rating": 4.8,
            "image_url": "https://images.unsplash.com/photo-1532712938310-34cb3982ef74?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NDQ2Mzl8MHwxfHNlYXJjaHwxfHx3ZWRkaW5nfGVufDB8fHx8MTc1NDEzOTg0MHww&ixlib=rb-4.1.0&q=85",
            "contact_phone": "555-0101",
            "contact_email": "royal@palace.com",
            "availability": True
        },
        {
            "name": "Gourmet Delights Catering",
            "category": "catering",
            "description": "Premium catering service specializing in wedding cuisine and multi-course meals",
            "price_range": "$50 - $150 per person",
            "location": "City Center",
            "rating": 4.6,
            "image_url": "https://images.unsplash.com/photo-1520854221256-17451cc331bf?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NDQ2Mzl8MHwxfHNlYXJjaHwyfHx3ZWRkaW5nfGVufDB8fHx8MTc1NDEzOTg0MHww&ixlib=rb-4.1.0&q=85",
            "contact_phone": "555-0202",
            "contact_email": "info@gourmetdelights.com",
            "availability": True
        },
        {
            "name": "Artistic Touch Decorators",
            "category": "decoration",
            "description": "Creative decoration services for weddings, birthdays and special events",
            "price_range": "$2000 - $8000",
            "location": "Midtown",
            "rating": 4.7,
            "image_url": "https://images.unsplash.com/photo-1519741497674-611481863552?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NDQ2Mzl8MHwxfHNlYXJjaHwzfHx3ZWRkaW5nfGVufDB8fHx8MTc1NDEzOTg0MHww&ixlib=rb-4.1.0&q=85",
            "contact_phone": "555-0303",
            "contact_email": "contact@artistictouch.com",
            "availability": True
        },
        {
            "name": "Eternal Moments Photography",
            "category": "photography",
            "description": "Professional wedding and event photography capturing your special moments",
            "price_range": "$1500 - $5000",
            "location": "Uptown",
            "rating": 4.9,
            "image_url": "https://images.unsplash.com/photo-1606216794074-735e91aa2c92?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NDQ2Mzl8MHwxfHNlYXJjaHw0fHx3ZWRkaW5nfGVufDB8fHx8MTc1NDEzOTg0MHww&ixlib=rb-4.1.0&q=85",
            "contact_phone": "555-0404",
            "contact_email": "book@eternalmoments.com",
            "availability": True
        },
        {
            "name": "Glamour Makeup Studio",
            "category": "makeup",
            "description": "Professional bridal makeup and styling services for your perfect look",
            "price_range": "$300 - $800",
            "location": "Fashion District",
            "rating": 4.5,
            "image_url": "https://images.unsplash.com/photo-1527529482837-4698179dc6ce?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NTY2Njd8MHwxfHNlYXJjaHw0fHxjZWxlYnJhdGlvbnxlbnwwfHx8fDE3NTQxMzk4NDd8MA&ixlib=rb-4.1.0&q=85",
            "contact_phone": "555-0505",
            "contact_email": "glamour@makeupartist.com",
            "availability": True
        },
        {
            "name": "Beats & Rhythm DJ Services",
            "category": "dj",
            "description": "High-energy DJ services for weddings and parties with premium sound system",
            "price_range": "$800 - $2500",
            "location": "Entertainment Zone",
            "rating": 4.4,
            "image_url": "https://images.pexels.com/photos/3171837/pexels-photo-3171837.jpeg",
            "contact_phone": "555-0606",
            "contact_email": "party@beatsrhythm.com",
            "availability": True
        }
    ]
    
    # Add IDs and timestamps
    for service in sample_services:
        service["id"] = str(uuid.uuid4())
        service["created_at"] = datetime.utcnow()
    
    await db.services.insert_many(sample_services)
    return {"message": "Sample data initialized successfully", "count": len(sample_services)}

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()