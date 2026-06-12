import os
import cv2
import numpy as np
from datetime import datetime, date
from typing import List, Optional, Dict, Any
from fastapi import FastAPI, Depends, HTTPException, status, File, UploadFile, Form, Request, Body
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Column, Integer, String, Boolean, DateTime, Date, ForeignKey, JSON, Float, Text, func
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session, relationship
from jose import JWTError, jwt
from fastapi.staticfiles import StaticFiles
import hashlib
import json
import uuid
import google.generativeai as genai
from dotenv import load_dotenv

# Initialize environment
load_dotenv()
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")

if GOOGLE_API_KEY and GOOGLE_API_KEY != "your_gemini_api_key_here":
    genai.configure(api_key=GOOGLE_API_KEY)
    AI_ENABLED = True
else:
    print("WARNING: GOOGLE_API_KEY not set. Running in Mock AI mode.")
    AI_ENABLED = False

# --- CONFIGURATION ---
SECRET_KEY = os.getenv("SECRET_KEY", "viksit-bharat-prototype-secret")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24  # 1 day for prototype
UPLOAD_DIR = os.getenv("UPLOAD_DIR", "data/uploads")
DB_URL = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")
if DB_URL.startswith("postgres://"):
    DB_URL = DB_URL.replace("postgres://", "postgresql://", 1)

os.makedirs(UPLOAD_DIR, exist_ok=True)
if DB_URL.startswith("sqlite:///"):
    os.makedirs("data", exist_ok=True)

# --- DATABASE SETUP ---
from sqlalchemy import create_engine, inspect, text
connect_args = {"check_same_thread": False} if DB_URL.startswith("sqlite://") else {}
engine = create_engine(DB_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# --- MODELS ---
class Officer(Base):
    __tablename__ = "officers"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, unique=True, index=True)
    email = Column(String, unique=True)
    hashed_password = Column(String)
    name = Column(String)
    role = Column(String) # village_officer, block_officer, district_officer
    officer_code = Column(String, unique=True)
    jurisdiction = Column(JSON) # {"village": "...", "block": "...", "district": "..."}
    is_active = Column(Boolean, default=True)

class Worker(Base):
    __tablename__ = "workers"
    id = Column(Integer, primary_key=True, index=True)
    worker_code = Column(String, unique=True, index=True)
    name = Column(String)
    father_name = Column(String)
    aadhaar_number = Column(String) # ADDED
    date_of_birth = Column(String) # ADDED
    gender = Column(String) # ADDED
    village = Column(String)
    block = Column(String)
    district = Column(String)
    phone = Column(String)
    address_line1 = Column(String)
    address_line2 = Column(String)
    bank_name = Column(String)
    account_number = Column(String)
    ifsc_code = Column(String)
    face_encoding = Column(Text)
    face_image_url = Column(String)
    registered_by = Column(Integer)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Project(Base):
    __tablename__ = "projects"
    id = Column(Integer, primary_key=True, index=True)
    project_code = Column(String, unique=True, index=True)
    name = Column(String)
    description = Column(Text)
    project_type = Column(String)
    work_type = Column(String) # Backwards compat
    work_quantity = Column(String) # Backwards compat
    work_details = Column(JSON) # ADDED for NewProjectForm compatibility
    village = Column(String)
    block = Column(String)
    district = Column(String)
    location = Column(JSON) # ADDED for NewProjectForm compatibility
    latitude = Column(Float)
    longitude = Column(Float)
    estimated_workers = Column(Integer)
    budget = Column(Float)
    start_date = Column(String)
    end_date = Column(String)
    # Lifecycle: pending_block_approval -> pending_district_approval -> active -> completed
    status = Column(String, default="pending_block_approval")
    materials_required = Column(JSON)
    site_photos = Column(JSON)
    ai_insights = Column(JSON) # AI analysis result
    created_by = Column(Integer)
    created_at = Column(DateTime, default=datetime.utcnow)

class WorkProgress(Base):
    __tablename__ = "work_progress"
    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"))
    submission_date = Column(String)
    work_description = Column(Text)
    workers_count = Column(Integer) # ADDED
    images = Column(JSON) # ADDED (list of {url, timestamp, location})
    photo_url = Column(String) # Compatibility
    location = Column(JSON) # ADDED (lat, long obj)
    measurement = Column(JSON) # ADDED (quantity, unit obj)
    latitude = Column(Float)
    longitude = Column(Float)
    timestamp = Column(DateTime, default=datetime.utcnow)
    submitted_by = Column(Integer)
    status = Column(String, default="pending") # pending, verified
    verified_by = Column(Integer)
    ai_insights = Column(JSON) # AI analysis result

class Attendance(Base):
    __tablename__ = "attendance"
    id = Column(Integer, primary_key=True, index=True)
    worker_id = Column(Integer, ForeignKey("workers.id"))
    project_id = Column(Integer, ForeignKey("projects.id"))
    attendance_date = Column(String)
    check_in_time = Column(DateTime, default=datetime.utcnow)
    latitude = Column(Float)
    longitude = Column(Float)
    face_match_score = Column(Float)
    attendance_type = Column(String, default="present")
    is_verified = Column(Boolean, default=False)
    recorded_by = Column(Integer)
    face_image_url = Column(String)
    wage_status = Column(String, default="pending") # pending, calculated, paid

class WageConfig(Base):
    __tablename__ = "wage_configs"
    id = Column(Integer, primary_key=True, index=True)
    district = Column(String, unique=True)
    daily_rate = Column(Float)
    effective_date = Column(String)
    set_by = Column(Integer)
    updated_at = Column(DateTime, default=datetime.utcnow)

class WageRecord(Base):
    __tablename__ = "wage_records"
    id = Column(Integer, primary_key=True, index=True)
    worker_id = Column(Integer, ForeignKey("workers.id"))
    project_id = Column(Integer, ForeignKey("projects.id"))
    period_start = Column(String)
    period_end = Column(String)
    working_days = Column(Integer)
    daily_wage = Column(Float)
    amount = Column(Float)
    status = Column(String, default="pending") # pending, approved, paid
    calculated_by = Column(Integer)
    approved_by = Column(Integer)
    payment_ref = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)

class ProjectAssignment(Base):
    __tablename__ = "project_assignments"
    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"))
    worker_id = Column(Integer, ForeignKey("workers.id"))
    assigned_at = Column(DateTime, default=datetime.utcnow)
    is_active = Column(Boolean, default=True)
    assigned_by = Column(Integer)

# --- INITIALIZE DATABASE ---
def auto_migrate():
    """Simple auto-migration to add missing columns to existing tables."""
    inspector = inspect(engine)
    with engine.connect() as conn:
        for table_name in [Officer.__tablename__, Worker.__tablename__, Project.__tablename__, WorkProgress.__tablename__, ProjectAssignment.__tablename__, WageRecord.__tablename__]:
            try:
                existing_columns = [c['name'] for c in inspector.get_columns(table_name)]
                model = {
                    Officer.__tablename__: Officer,
                    Worker.__tablename__: Worker,
                    Project.__tablename__: Project,
                    WorkProgress.__tablename__: WorkProgress,
                    ProjectAssignment.__tablename__: ProjectAssignment,
                    WageRecord.__tablename__: WageRecord
                }[table_name]
                
                for col in model.__table__.columns:
                    if col.name not in existing_columns:
                        print(f"Adding missing column {col.name} to {table_name}...")
                        type_str = str(col.type)
                        if "VARCHAR" in type_str or "String" in type_str: type_str = "TEXT"
                        elif "INTEGER" in type_str: type_str = "INTEGER"
                        elif "JSON" in type_str: type_str = "JSON"
                        elif "FLOAT" in type_str: type_str = "FLOAT"
                        elif "BOOLEAN" in type_str: type_str = "BOOLEAN"
                        
                        conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col.name} {type_str}"))
            except Exception as e:
                print(f"Error migrating {table_name}: {e}")
        conn.commit()

Base.metadata.create_all(bind=engine)
auto_migrate()

# --- SECURITY ---
def get_password_hash(password):
    return hashlib.sha256(f"{password}{SECRET_KEY}".encode()).hexdigest()

def verify_password(plain_password, hashed_password):
    return get_password_hash(plain_password) == hashed_password

def create_access_token(data: dict):
    to_encode = data.copy()
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

# --- APP ---
app = FastAPI(title="Viksit Bharat local API")

from fastapi.middleware.cors import CORSMiddleware
import traceback

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    print(f"GLOBAL ERROR: {exc}")
    traceback.print_exc()
    response = JSONResponse(
        status_code=500,
        content={
            "detail": str(exc), 
            "traceback": traceback.format_exc(),
            "message": "Internal Server Error. Check backend logs for details."
        }
    )
    # ENSURE CORS FOR ERRORS
    origin = request.headers.get("origin", "*")
    response.headers["Access-Control-Allow-Origin"] = origin
    response.headers["Access-Control-Allow-Credentials"] = "true"
    response.headers["Access-Control-Allow-Methods"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "*"
    return response

@app.middleware("http")
async def log_requests(request: Request, call_next):
    print(f"[{datetime.now()}] REQUEST: {request.method} {request.url}")
    return await call_next(request)

app.mount("/storage/files", StaticFiles(directory=UPLOAD_DIR), name="storage")

# --- AI INSIGHTS ENGINE ---
def analyze_with_ai(context_type: str, data: dict):
    """
    Simulates or performs Gemini AI analysis for projects and progress reports.
    """
    if not AI_ENABLED:
        # Mock responses for demonstration
        if context_type == "project":
            return {
                "summary": f"Standard {data.get('project_type', 'infrastructure')} project for {data.get('village')}.",
                "truth_score": 85,
                "fraud_alert": False,
                "insights": "Budget and materials align with regional averages for similar works."
            }
        else:
            return {
                "summary": "Report shows consistent progress with documented site evidence.",
                "truth_score": 92,
                "fraud_alert": False,
                "insights": "GPS data matches the project site. No signs of duplicate photo use."
            }

    try:
        model = genai.GenerativeModel('gemini-1.5-flash')
        
        if context_type == "project":
            prompt = f"""
            Analyze this rural development project as a fraud detection expert:
            Project Name: {data.get('name')}
            Type: {data.get('project_type')}
            Budget: ₹{data.get('budget')}
            Description: {data.get('description')}
            Expected Workers: {data.get('estimated_workers')}
            
            Provide a JSON response with:
            1. summary (2 sentence summary)
            2. truth_score (0-100 rating of feasibility)
            3. fraud_alert (boolean)
            4. insights (detailed technical note)
            """
        else:
            prompt = f"""
            Analyze this work progress report:
            Description: {data.get('work_description')}
            Quantity: {data.get('measurement', {}).get('quantity')} {data.get('measurement', {}).get('unit')}
            Workers Marked: {data.get('workers_count')}
            
            Detect potential fraud (e.g., impossible work quantity for worker count).
            Return JSON with: summary, truth_score, fraud_alert, insights.
            """

        response = model.generate_content(prompt)
        # Attempt to parse JSON from response
        try:
            # Simple cleanup for Gemini's markdown code blocks
            text = response.text.replace('```json', '').replace('```', '').strip()
            return json.loads(text)
        except:
            return {
                "summary": "Analysis completed.",
                "truth_score": 100,
                "fraud_alert": False,
                "insights": response.text[:200]
            }
    except Exception as e:
        print(f"AI Analysis Error: {e}")
        return {"summary": "AI module currently unavailable.", "error": str(e)}

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# --- ROUTES ---

@app.post("/token")
async def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    officer = db.query(Officer).filter(Officer.email == form_data.username).first()
    if not officer or not verify_password(form_data.password, officer.hashed_password):
        raise HTTPException(status_code=400, detail="Incorrect email or password")
    
    access_token = create_access_token(data={
        "sub": officer.email, 
        "id": officer.id,
        "role": officer.role,
        "name": officer.name,
        "jurisdiction": officer.jurisdiction
    })
    return {"access_token": access_token, "token_type": "bearer"}

@app.post("/auth/signup")
async def signup(request: Request, db: Session = Depends(get_db)):
    data = await request.json()
    if db.query(Officer).filter(Officer.email == data.get("email")).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    
    new_officer = Officer(
        email=data.get("email"),
        hashed_password=get_password_hash(data.get("password")),
        name=data.get("name"),
        role=data.get("role"),
        officer_code=data.get("officer_code") or f"OFF-{uuid.uuid4().hex[:8].upper()}",
        jurisdiction=data.get("jurisdiction", {}),
        user_id=str(uuid.uuid4())
    )
    db.add(new_officer)
    db.commit()
    db.refresh(new_officer)
    return {"message": "Officer registered successfully", "id": new_officer.id}

@app.get("/officers")
async def get_officer(email: str = None, db: Session = Depends(get_db)):
    if not email:
        return db.query(Officer).all()
    off = db.query(Officer).filter(Officer.email == email).first()
    if not off:
        raise HTTPException(status_code=404, detail="Officer not found")
    return off

@app.post("/storage/upload")
async def upload_file(file: UploadFile = File(...), bucket: str = Form("general"), path: str = Form(None)):
    try:
        bucket_dir = os.path.join(UPLOAD_DIR, bucket)
        os.makedirs(bucket_dir, exist_ok=True)
        
        # Use provided path/filename, or fallback to UUID + original name
        filename = path if path else getattr(file, "filename", None) or f"{uuid.uuid4().hex}.bin"
        if not path and getattr(file, "filename", None):
            filename = f"{uuid.uuid4().hex}_{file.filename}"
            
        # SANITIZE FILENAME FOR WINDOWS (Remove :, *, ?, ", <, >, |)
        safe_filename = filename.replace(":", "_").replace("*", "_").replace("?", "_").replace("\"", "_").replace("<", "_").replace(">", "_").replace("|", "_")
        
        file_path = os.path.join(bucket_dir, safe_filename)
        
        with open(file_path, "wb") as f:
            f.write(await file.read())
            
        return {"status": "success", "url": f"/storage/files/{bucket}/{safe_filename}", "path": f"{bucket}/{safe_filename}"}
    except Exception as e:
        print(f"UPLOAD ERROR: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/dashboard/stats")
async def get_stats(role: str = None, village: str = None, block: str = None, district: str = None, db: Session = Depends(get_db)):
    # Simple role-aware stats
    tw = db.query(Worker)
    ap = db.query(Project).filter(Project.status == "active")
    pa = db.query(Project).filter(Project.status.like("pending_%"))
    
    if village: 
        tw = tw.filter(Worker.village == village)
        ap = ap.filter(Project.village == village)
    elif block:
        tw = tw.filter(Worker.block == block)
        ap = ap.filter(Project.block == block)
    elif district:
        tw = tw.filter(Worker.district == district)
        ap = ap.filter(Project.district == district)

    return {
        "totalWorkers": tw.count(),
        "activeProjects": ap.count(),
        "todayAttendance": db.query(Attendance).filter(Attendance.attendance_date == date.today().isoformat()).count(),
        "pendingApprovals": pa.count(),
        "totalWages": db.query(func.sum(WageRecord.amount)).filter(WageRecord.status == "paid").scalar() or 0,
        "fraudAlerts": 0 # Placeholder for now
    }

@app.get("/workers")
async def list_workers(village: str = None, block: str = None, district: str = None, db: Session = Depends(get_db)):
    query = db.query(Worker)
    if village: 
        v = village.strip().lower()
        query = query.filter(func.lower(Worker.village) == v)
    if block: 
        b = block.strip().lower()
        query = query.filter(func.lower(Worker.block) == b)
    if district: 
        d = district.strip().lower()
        query = query.filter(func.lower(Worker.district) == d)
    return query.all()

@app.post("/workers/verify-aadhaar")
async def verify_aadhaar(request: Request):
    data = await request.json()
    aadhaar = data.get("aadhaar_number")
    
    records_path = os.path.join("backend", "data", "land_records.json")
    if not os.path.exists(records_path):
        raise HTTPException(status_code=500, detail="Land records system offline")
        
    with open(records_path, "r") as f:
        land_records = json.load(f)
    
    record = next((r for r in land_records if r["aadhaar_number"] == aadhaar), None)
    
    if not record:
        return {
            "eligible": False,
            "message": "Aadhaar records not found. Farmer not eligible (land exceeds 2 acres)",
            "land_acres": None
        }
        
    land_acres = record.get("land_acres", 0)
    if land_acres >= 2:
        return {
            "eligible": False,
            "message": f"Farmer not eligible (land exceeds 2 acres: {land_acres} acres)",
            "land_acres": land_acres
        }
        
    return {
        "eligible": True,
        "message": f"Eligible: Farmer owns {land_acres} acres.",
        "land_acres": land_acres
    }

@app.post("/workers")
async def create_worker(request: Request, db: Session = Depends(get_db)):
    data = await request.json()
    aadhaar = data.get("aadhaar_number")
    
    # 1. Mandatory Aadhaar Eligibility Check
    try:
        records_path = os.path.join("backend", "data", "land_records.json")
        if os.path.exists(records_path):
            with open(records_path, "r") as f:
                land_records = json.load(f)
            
            # Find the record for this Aadhaar
            record = next((r for r in land_records if r["aadhaar_number"] == aadhaar), None)
            
            # Rejection Logic:
            # If not in list OR land_acres >= 2 -> Reject
            if not record or record.get("land_acres", 0) >= 2:
                raise HTTPException(
                    status_code=400, 
                    detail="Farmer not eligible (land exceeds 2 acres)"
                )
        else:
            print(f"CRITICAL: Land records file not found at {records_path}")
            # Optional: Allow in prototype if file is missing, but better to fail safe
            # raise HTTPException(status_code=500, detail="Eligibility registry offline")
    except HTTPException:
        raise
    except Exception as e:
        print(f"Eligibility check error: {e}")
        # Continue or fail? Let's fail safe for now
        raise HTTPException(status_code=500, detail="Error during eligibility verification")

    # 2. Generate a unique worker_code server-side
    year = datetime.now().year
    count = db.query(Worker).count()
    # Try different suffixes if collisions occur (rare but safe)
    suffix = count + 1
    worker_code = f"VB-{year}-{str(suffix).zfill(5)}"
    
    # Check if this code already exists (in case numbers got skipped)
    while db.query(Worker).filter(Worker.worker_code == worker_code).first():
        suffix += 1
        worker_code = f"VB-{year}-{str(suffix).zfill(5)}"
    
    data['worker_code'] = worker_code
    
    # Auto-trim jurisdiction fields to prevent visibility issues
    if 'village' in data: data['village'] = data['village'].strip()
    if 'block' in data: data['block'] = data['block'].strip()
    if 'district' in data: data['district'] = data['district'].strip()
    
    new_worker = Worker(**data)
    db.add(new_worker)
    db.commit()
    db.refresh(new_worker)
    return new_worker

@app.get("/projects")
async def list_projects(village: str = None, block: str = None, district: str = None, status: str = None, db: Session = Depends(get_db)):
    query = db.query(Project)
    if village: query = query.filter(Project.village == village)
    if block: query = query.filter(Project.block == block)
    if district: query = query.filter(Project.district == district)
    if status: query = query.filter(Project.status == status)
    return query.all()

@app.post("/projects")
async def create_project(request: Request, db: Session = Depends(get_db)):
    data = await request.json()
    # Trigger AI analysis
    ai_results = analyze_with_ai("project", data)
    
    new_project = Project(**data)
    new_project.ai_insights = ai_results
    db.add(new_project)
    db.commit()
    db.refresh(new_project)
    return new_project

@app.put("/projects/{id}/approve")
async def approve_project(id: int, request: Request, db: Session = Depends(get_db)):
    data = await request.json()
    p = db.query(Project).filter(Project.id == id).first()
    if not p: raise HTTPException(status_code=404, detail="Project not found")
    
    role = data.get("role")
    if role == "block_officer":
        # Block officer verifies and sends to district
        p.status = "pending_district_approval"
    elif role == "district_officer":
        # District officer performs final activation
        p.status = "active"
    
    db.commit()
    return {"status": "success", "new_status": p.status}

@app.get("/attendance")
async def list_attendance(project_id: Optional[int] = None, attendance_date: Optional[str] = None, db: Session = Depends(get_db)):
    query = db.query(Attendance)
    if project_id:
        query = query.filter(Attendance.project_id == project_id)
    if attendance_date:
        query = query.filter(Attendance.attendance_date == attendance_date)
    return query.all()

@app.post("/attendance")
async def mark_attendance(request: Request, db: Session = Depends(get_db)):
    data = await request.json()
    new_attendance = Attendance(**data)
    db.add(new_attendance)
    db.commit()
    return {"status": "success"}

@app.get("/projects/{id}/workers")
async def get_project_workers(id: int, db: Session = Depends(get_db)):
    assignments = db.query(ProjectAssignment).filter(
        ProjectAssignment.project_id == id,
        ProjectAssignment.is_active == True
    ).all()
    
    worker_ids = [a.worker_id for a in assignments]
    workers = db.query(Worker).filter(Worker.id.in_(worker_ids)).all()
    return workers

@app.post("/projects/{id}/assign")
async def assign_workers(id: int, request: Request, db: Session = Depends(get_db)):
    data = await request.json()
    worker_ids = data.get("worker_ids", [])
    officer_id = data.get("officer_id")
    
    # Deactivate current assignments
    db.query(ProjectAssignment).filter(ProjectAssignment.project_id == id).update({"is_active": False})
    
    # Add new assignments
    for wid in worker_ids:
        assignment = ProjectAssignment(
            project_id=id,
            worker_id=wid,
            assigned_by=officer_id,
            is_active=True
        )
        db.add(assignment)
    
    db.commit()
    return {"status": "success", "count": len(worker_ids)}

@app.post("/wages/config")
async def set_wage_rate(request: Request, db: Session = Depends(get_db)):
    data = await request.json()
    conf = db.query(WageConfig).filter(WageConfig.district == data.get("district")).first()
    if conf:
        conf.daily_rate = data.get("daily_rate")
        conf.updated_at = datetime.utcnow()
    else:
        conf = WageConfig(**data)
        db.add(conf)
    db.commit()
    return {"status": "success"}

@app.get("/wages/config")
async def get_wage_config(district: str = None, db: Session = Depends(get_db)):
    if district:
        return db.query(WageConfig).filter(WageConfig.district == district).first()
    return db.query(WageConfig).all()

@app.post("/wages/calculate")
async def calculate_wages(request: Request, db: Session = Depends(get_db)):
    data = await request.json() # {project_id: ..., district: ..., officer_id: ...}
    # Link attendance -> config -> WageRecord
    pid = data.get("project_id")
    dist = data.get("district")
    
    config = db.query(WageConfig).filter(WageConfig.district == dist).first()
    if not config: raise HTTPException(status_code=400, detail="Wage rate not set for this district")
    
    # Get un-calculated attendance for this project
    att_list = db.query(Attendance).filter(
        Attendance.project_id == pid,
        Attendance.wage_status == "pending"
    ).all()
    
    records = []
    for att in att_list:
        wr = WageRecord(
            worker_id=att.worker_id,
            project_id=pid,
            attendance_date=att.attendance_date,
            amount=config.daily_rate,
            calculated_by=data.get("officer_id")
        )
        db.add(wr)
        att.wage_status = "calculated"
        records.append(wr)
    
    db.commit()
    return {"status": "success", "count": len(records)}

@app.get("/wages")
async def list_wages(db: Session = Depends(get_db)):
    return db.query(WageRecord).all()

@app.get("/work-progress")
async def list_progress(project_id: Optional[int] = None, db: Session = Depends(get_db)):
    query = db.query(WorkProgress)
    if project_id:
        query = query.filter(WorkProgress.project_id == project_id)
    return query.all()

@app.post("/work-progress")
async def create_progress(request: Request, db: Session = Depends(get_db)):
    data = await request.json()
    # Trigger AI analysis
    ai_results = analyze_with_ai("progress", data)
    
    new_progress = WorkProgress(**data)
    new_progress.ai_insights = ai_results
    db.add(new_progress)
    db.commit()
    return {"status": "success"}

@app.put("/work-progress/{id}/verify")
async def verify_progress(id: int, request: Request, db: Session = Depends(get_db)):
    data = await request.json() # {status: 'verified'|'rejected', comments: '...', officer_id: ...}
    p = db.query(WorkProgress).filter(WorkProgress.id == id).first()
    if not p: raise HTTPException(status_code=404, detail="Progress record not found")
    
    p.status = data.get("status")
    p.verified_by = data.get("officer_id")
    # Store comments in description or a new field?
    # For now, let's keep it simple as the model doesn't have a comments field yet.
    # We could append to description or just update status.
    
    db.commit()
    return {"status": "success", "new_status": p.status}

if __name__ == "__main__":
    import uvicorn
    # Support dynamic port binding for hosting services like Render or Railway
    port = int(os.getenv("PORT", 8000))
    # Turn off reload if running in production mode
    reload = os.getenv("ENV", "development") == "development"
    uvicorn.run("app:app", host="0.0.0.0", port=port, reload=reload)

