# AWS Infrastructure Resources (VPC & Subnets Ready)

- **VPC ID**: `vpc-0de9e9cd6cf5b3be4`
- **Private Subnet A (AZ-a)**: `subnet-07e875e78ca70a722`
- **Private Subnet B (AZ-b)**: `subnet-03cf9241fb649b5c1`
- **Aurora Security Group**: `sg-0b658c8afd40d5017`
- **Lambda Security Group**: `sg-07d4c4978ec57c9b6`
- **Region**: `us-east-1`

# API

- **Invoke URL**: `https://68wnttcz0k.execute-api.us-east-1.amazonaws.com`
- **Health Check Route**: `GET /health`

# Cloud SQL Playground - API Gateway Route Specifications

| Method   | Resource Path              | Lambda Function ปลายทาง     | ผู้รับผิดชอบ | ต้องมี Authorizer หรือไม่ | วัตถุประสงค์การทำงาน                                                                         |
| -------- | -------------------------- | ---------------------------------- | :----------------------: | :------------------------------------: | ---------------------------------------------------------------------------------------------------------------- |
| `GET`  | `/health`                | `test-infra-lambda`              |          คน 1          |           ไม่ต้องมี           | ตรวจสอบสถานะความพร้อมของ API Gateway และเครือข่าย VPC                        |
| `POST` | `/auth/login`            | `auth-login-lambda`              |          คน 3          |           ไม่ต้องมี           | ตรวจสอบบัญชีผู้ใช้และออก JWT Bearer Token                                                |
| `POST` | `/api/playground/create` | `playground-provisioning-lambda` |          คน 4          |              ต้องมี              | สร้าง database และ role ชื่อ `stu_<uid>` บน RDS PostgreSQL (ใช้ schema `workspace` ภายใน database นั้น) และบันทึกสถานะลง DynamoDB      |
| `POST` | `/api/playground/share`  | `playground-share-lambda`        |          คน 4          |              ต้องมี              | สร้าง Short Link (Unique Hash) และบันทึก State คำสั่ง SQL ลง DynamoDB                      |
| `GET`  | `/api/playground/share`  | `playground-share-lambda`        |          คน 4          |           ไม่ต้องมี           | ดึง State คำสั่ง SQL และ Dataset ที่แชร์ผ่าน Query Parameter (`?id=xxx`)                |
| `POST` | `/api/query/execute`     | `query-execution-lambda`         |          คน 4          |              ต้องมี              | รันคำสั่ง SQL, ดึงผล Visual EXPLAIN JSON และจับเวลา Execution Time                       |
| `POST` | `/api/dataset/load`      | `dataset-metadata-lambda`        |          คน 5          |              ต้องมี              | โหลดไฟล์ตัวอย่าง (.csv/.sql) จาก S3 Data Bucket เข้าสู่ Schema ผู้ใช้บน Aurora |
| `POST` | `/api/dataset/reset`     | `dataset-metadata-lambda`        |          คน 5          |              ต้องมี              | ลบและสร้าง Schema ใหม่ (`DROP SCHEMA ... CASCADE`) พร้อมรัน Seed Data ตั้งต้น     |
| `GET`  | `/api/schema/metadata`   | `dataset-metadata-lambda`        |          คน 5          |              ต้องมี              | ดึงรายชื่อตาราง, Data Types, PK และ FK ไปเรนเดอร์ Interactive ER Diagram             |

Auto-Cleanup Lambda (คน 5): ไม่ต้องสร้าง Route บน API Gateway เพราะฟังก์ชันนี้ทำงานเบื้องหลัง (Background Task) โดยถูกเรียกผ่าน Amazon EventBridge scheduled rule ทุก 5 นาที (`rate(5 minutes)`) เพื่อลบ database และ role `stu_<uid>` พร้อม secret และ session ของ Playground ที่หมดอายุ