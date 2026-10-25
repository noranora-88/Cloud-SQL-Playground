# Account Migration & One-Click Setup Guide

This guide describes how to replicate and provision the complete **Cloud SQL Playground** infrastructure and application stack from scratch onto a fresh **AWS Account** (such as an AWS Academy Learner Lab) using an automated setup script.

---

## 1. System Architecture

The automated setup provisions a private, secure multi-tenant environment using standard **Amazon RDS PostgreSQL (db.t3.micro)** (not Aurora, chosen to fit Learner Lab quota limits; the Learner Lab budget is $50 for the entire term and the team's estimated $47–$51 is close to that line):

![สถาปัตยกรรมที่สคริปต์ติดตั้งสร้าง: เบราว์เซอร์เรียก API Gateway ไป Router Lambda ใน VPC ซึ่งใช้ RDS PostgreSQL ผ่าน private subnet และใช้ S3, DynamoDB, Secrets Manager ผ่าน VPC endpoint ส่วน EventBridge เรียก sqlpg-cleanup ทุก 5 นาที](images/architecture.png)

<details>
<summary>ซอร์ส Mermaid (แก้ไขได้)</summary>

```mermaid
flowchart TD
    Client["Client / Web Frontend / E2E Runner"] -->|HTTP API Request| APIGW["API Gateway (HTTP API v2)"]
    
    subgraph Auth ["Authentication & Routing"]
        APIGW -->|Request Authorizer| Auth["JwtLambdaAuthorizer\n(test-infra-lambda)"]
        APIGW -->|Proxy Integration| Router["test-infra-lambda\n(app.py Router)"]
    end

    subgraph VPC ["Private VPC (sql-playground-vpc)"]
        Router -->|Port 5432| RDS["RDS PostgreSQL (db.t3.micro)\nInstance: sqlpg-postgres\nDB: playground"]
        Cleanup["Lambda: sqlpg-cleanup\n(DRY_RUN=true)"] -->|Cascade Drop| RDS
        VPCE_SM["Secrets Manager VPCE\n(Interface Endpoint)"] --- Router
        VPCE_SM --- Cleanup
    end
    
    EventBridge["EventBridge Scheduler\n(sqlpg-cleanup-every-5min)"] -.->|Rate 5 min| Cleanup
    
    Router -->|Auth & History| DDB["DynamoDB Tables\n(users, playgrounds, shares, history)"]
    Router -->|Secrets Lookup| SM["AWS Secrets Manager\n(master-credentials, jwt-secret)"]
    Router -->|Presigned URLs & Datasets| S3["S3 Bucket\n(sqlpg-data-2026-account_id)"]
```

</details>

---

## 2. Prerequisites

1. **Local Tooling:**
   * Python 3.12 (or 3.11+)
   * AWS CLI v2 (`aws --version`)
   * Git (`git --version`)
2. **Repository Setup:**
   ```bash
   git clone https://github.com/dewdew978/Cloud-AWS.git
   cd Cloud-AWS
   git checkout feature/account-migration-script
   ```
3. **AWS Credentials for Target Account:**
   * In your AWS Academy / Vocareum Learner Lab, navigate to **AWS Details** -> click **Show** next to AWS CLI.
   * Paste the temporary credentials into `~/.aws/credentials` (on Windows: `C:\Users\<username>\.aws\credentials`):
     ```ini
     [default]
     aws_access_key_id = ASIA...
     aws_secret_access_key = ...
     aws_session_token = IQoJ...
     ```
   * Confirm credentials are active:
     ```bash
     aws sts get-caller-identity
     ```

---

## 3. One-Click Automated Setup

From the repository root, run the setup script:

```bash
python scripts/setup_new_account.py
```

### Optional Arguments:
* `--region <region>`: Specify target AWS region (default: `us-east-1`).
* `--skip-rds-wait`: Launch RDS asynchronously. The script stores the generated master password in Secrets Manager before creating the instance, then halts before deploying database-dependent Lambdas until the instance receives an active endpoint address. Re-run without the flag to continue; the stored password is reused.
* `--reset-master-password`: Only for an existing `sqlpg-postgres` whose `sqlpg/master-credentials` secret has no password. Sets the instance's master password to the stored (or a new) value. Without it the script stops with an error instead of guessing.

---

## 4. Resources Provisioned

The automation provisions the following resources:

| Layer | Resources Provisioned | Notes |
|---|---|---|
| **Networking** | VPC, 2 Private Subnets, Route Table, S3/DynamoDB Gateway Endpoints, Secrets Manager Interface Endpoint | Managed via `infra/vpc-core.yaml` CloudFormation |
| **Security** | `LambdaSecurityGroup` (HTTPS port 443 ingress), `AuroraSecurityGroup` (Port 5432 ingress from Lambda SG) | Strict security group isolation |
| **Secrets Manager** | `jwt-secret` (cryptographically random signing key), `sqlpg/master-credentials` (RDS host, port, credentials) | Preserves existing secrets on re-run |
| **Database** | Amazon RDS PostgreSQL (`sqlpg-postgres`), Engine 16, Class `db.t3.micro`, Storage 20GB gp2 | Private-only, within Learner Lab limits |
| **DynamoDB** | `sqlpg-users`, `sqlpg-playgrounds`, `sqlpg-shares`, `sqlpg-query-history` (On-Demand billing) | Automatically seeds 4 demo users (`student1-3`, `admin`) with default password `Demo#2026` |
| **S3 Storage** | `sqlpg-data-2026-<account_id>` | Uploads the three CSV datasets (`school`, `shop`, `company`) under `datasets/v2/<id>/` |
| **Serverless** | `test-infra-lambda` (Router, 128MB, 15s timeout), `sqlpg-cleanup` (Cleanup, 256MB, 120s timeout) | Packaged with dependencies (`pg8000`, `PyJWT`) in VPC |
| **API Gateway** | HTTP API v2 (`sqlpg-http-api`), `JwtLambdaAuthorizer` (REQUEST authorizer with simple responses), explicit routes according to `docs/api.md` | CORS enabled for `*` |
| **EventBridge** | Rule `sqlpg-cleanup-every-5min` targeting `sqlpg-cleanup` | Disabled by default (`DISABLED`) for cost and safety |

---

## 4.1 ขั้นตอนที่สคริปต์ไม่ได้ทำ (ต้องทำเองหลังสคริปต์จบ)

สคริปต์สร้างโครงระบบและอัปโหลด CSV แต่**ไม่ได้ทำให้ระบบพร้อมใช้งานเต็มรูปแบบ** ตรวจจาก `scripts/setup_new_account.py` แล้วพบว่าไม่มีขั้นต่อไปนี้ (ข้อความ `PROVISIONING COMPLETE` ที่สคริปต์พิมพ์หมายถึงสร้างทรัพยากรครบ ไม่ใช่ใช้งานได้ทันที):

| ขั้น | ทำไมต้องทำ | วิธีทำ |
|---|---|---|
| สร้าง template database `stu_template` | ถ้าไม่มี ทุก playground จะถูกคัดลอกจาก `template0` ไม่มีชุดตัวอย่าง `sample_*` และ database อื่นของ master ยังเปิดให้ผู้ใช้ต่อได้จนกว่าจะรันขั้นนี้ | invoke Lambda ตรงด้วย handler `lambdas.provisioning.setup_databases.lambda_handler` ในรูปแบบเดียวกับ Router (ต้องอยู่ใน VPC, timeout อย่างน้อย 60 วินาที) payload `{"confirm": "SETUP_DATABASES"}` (เพิ่ม `"rebuild": true` ถ้าชุดข้อมูลเปลี่ยน) ดูรายละเอียดที่ `database/README.md` และ docstring ของ `lambdas/provisioning/setup_databases.py` ตรวจว่า `still_open` เป็น `[]` |
| Build และอัปโหลดหน้าเว็บ | สคริปต์ไม่สร้างหน้าเว็บ | `cd frontend`, ตั้ง `VITE_API_BASE` เป็น URL ของ API Gateway ใหม่ และ `VITE_USE_MOCK=false` แล้ว `npm run build` อัปโหลดผลลัพธ์ขึ้น S3 ตามที่เลือก (ดู `frontend/README.md`) |
| เปิด Cleanup | สคริปต์สร้างไว้ในสถานะ `DISABLED` และ `DRY_RUN=true` (บรรทัด `DRY_RUN` และ `State="DISABLED"` ในสคริปต์) ถ้าไม่เปิด playground ที่ไม่ได้ใช้จะไม่ถูกลบ | เปิด rule `sqlpg-cleanup-every-5min` และตั้ง `DRY_RUN=false` ทั้ง Router และ Cleanup เมื่อพร้อมใช้งานจริง ตั้ง `IDLE_MINUTES` ให้ตรงกัน |

ข้อมูลที่**ไม่ถูกย้าย**ไปบัญชีใหม่: ข้อมูลใน database ของผู้ใช้ (playground เป็นของชั่วคราวและสร้างใหม่ได้), ประวัติ query, ลิงก์แชร์ และผู้ใช้ที่ admin สร้างเพิ่ม บัญชีเดโมถูกสร้างใหม่และได้ `user_id` ใหม่ทุกครั้ง บันทึกนี้ไม่มีเหตุผลที่ทีมบันทึกไว้ว่าทำไมไม่ย้ายข้อมูลผู้ใช้

---

## 5. Verification

Upon completion, the setup script prints the deployed API Gateway endpoint:

```text
=================================================================
      ✅ PROVISIONING COMPLETE & SYSTEM READY FOR USE!           
=================================================================

📌 API Gateway Base URL : https://xxxxxxxxxx.execute-api.us-east-1.amazonaws.com
📌 RDS Database Endpoint: sqlpg-postgres.xxxxxxxxxxxx.us-east-1.rds.amazonaws.com
📌 S3 Data Bucket       : sqlpg-data-2026-xxxxxxxxxxxx
📌 Router Lambda        : test-infra-lambda
📌 Cleanup Lambda       : sqlpg-cleanup (DRY_RUN=true, Schedule=DISABLED)
```

Run the live end-to-end verification suite against the new API endpoint:

```bash
python tests/run_live_e2e.py --base-url https://xxxxxxxxxx.execute-api.us-east-1.amazonaws.com --run
```

The runner has no default credentials and exits with an error unless `E2E_EMAIL` and `E2E_PASSWORD` are set. Use a dedicated demo account (the seeded accounts are listed in section 4) and set both variables in your shell first. The run creates, resets and deletes that account's playground and leaves a share snapshot.

---

## 6. Cost Optimization & Cleanup

To preserve AWS Learner Lab credits after testing:

* **Stop RDS PostgreSQL instance:**
  ```bash
  aws rds stop-db-instance --db-instance-identifier sqlpg-postgres
  ```
* **Restart when needed:**
  ```bash
  aws rds start-db-instance --db-instance-identifier sqlpg-postgres
  ```
