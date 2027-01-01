# RUNBOOK — ปล่อย ตรวจ และย้อนกลับ (Rollback)

ใช้กับ Railway service `data-api` (project `platform-data`) ตาม
[ADR-0004](diagrams/08-adr/ADR-0004-railway-serverless-cli-deploy.md)

- เรียบเรียงจากโค้ดและเอกสารใน repo เมื่อ 2027-01-01 โดยไม่ได้ปล่อยระบบหรือเปิดดู Railway
  ข้อมูลฝั่ง Railway มาจากบันทึกวันที่ 2026-11-03 จึงต้องดูค่าปัจจุบันก่อนลงมือ
- **[ยังไม่ได้พิสูจน์]** คือจุดที่ repo ไม่มีหลักฐาน รวมไว้ใน[ตารางท้ายไฟล์](#ยังไม่ได้พิสูจน์)
- repo นี้เป็น public ใช้ได้แค่ชื่อตัวแปร ห้ามใส่ค่า DSN, token หรือ key ในไฟล์นี้ ใน issue หรือใน PR

## ถ้ากำลังมีปัญหา

| อาการ | ไปที่ |
|---|---|
| เพิ่งปล่อยแล้วพัง และรุ่นใหม่ไม่ได้เพิ่ม migration | [ย้อนกลับ](#ย้อนกลับ-rollback) |
| เพิ่งปล่อยแล้วพัง และรุ่นใหม่เพิ่ม migration | [Migration](#migration) ก่อน อย่าเพิ่งย้อน |
| `/healthz` 200 แต่ `/readyz` 503 | [เมื่อ readyz เป็น 503](#เมื่อ-readyz-เป็น-503) |
| process ไม่ขึ้น | [ดู log](#ดู-log) |
| 401 ทุก route, 429 จาก debt, admission ค้าง | [21-incident-response.md](diagrams/21-incident-response.md) |

## ปล่อย

ปล่อยด้วยมือจาก CLI ไม่มี workflow ไหนปล่อยให้ และ CI ไม่ได้กั้นการปล่อย ผู้ปล่อยจึงต้องดูผล CI เอง

1. งานอยู่บน `main` แล้ว และ workflow `Check` กับ `CI` ของ commit นั้นผ่านทั้งคู่
   ตรวจซ้ำในเครื่องได้ด้วย `bash scripts/check.sh` (ไม่รวมเทสต์ที่ใช้ PostgreSQL ซึ่งรันใน `Check`)
2. จด commit SHA, เวลา และ deployment ที่ใช้อยู่ใน Railway ไว้เป็นจุดย้อนกลับ
   ต้องจดเอง เพราะ deployment จาก CLI ไม่มี commit SHA ติดไป
   ([22-dora.md](diagrams/22-dora.md))
3. ดูว่า `src/platform_data/migrations.py` เปลี่ยนจากรุ่นที่ใช้อยู่หรือไม่
   ถ้าเปลี่ยน ทำหัวข้อ [Migration](#migration) ให้จบก่อน
4. ตรวจว่า service มีตัวแปรครบ (ดู[ตัวแปร](#ตัวแปรของ-service))
5. ปล่อยจากไฟล์ที่ได้จาก `git archive main` ไม่ใช่จากโฟลเดอร์ทำงาน เพื่อไม่ให้ไฟล์ที่ยังไม่ commit ติดไป

   ```text
   git archive main    → แตกไฟล์ลงโฟลเดอร์ว่าง
   railway up --ci     → รันในโฟลเดอร์นั้น
   ```

   repo บันทึกไว้แค่สองคำสั่งนี้ ไม่มีวิธีแตกไฟล์และวิธีผูกโฟลเดอร์กับ project/service
   **[ยังไม่ได้พิสูจน์]** จึงต้องดูให้แน่ว่า CLI ชี้ไปที่ `platform-data` / `data-api` ก่อนรัน
6. ทำ[ตรวจหลังปล่อย](#ตรวจหลังปล่อย)ทันที

`Dockerfile` รัน `python -m platform_data serve` ด้วย UID 65532 ที่ port 8080 และไม่รัน migration
แต่บันทึกของ Railway ระบุ builder เป็น `RAILPACK` จึงยังไม่รู้ว่าของจริงสร้างจาก `Dockerfile` หรือไม่
**[ยังไม่ได้พิสูจน์]**

### ตัวแปรของ service

| ตัวแปร | จำเป็น | หมายเหตุ |
|---|---|---|
| `DATABASE_URL` | ใช่ | ตอน serve ต้องเป็น runtime role ห้ามใช้ DDL role |
| `JWT_ISSUER`, `JWT_AUDIENCE` | ใช่ | |
| `JWT_PUBLIC_KEY` หรือ `JWT_JWKS_URL` | อย่างใดอย่างหนึ่งเท่านั้น | ใส่ทั้งคู่หรือไม่ใส่เลย process จะไม่ขึ้น |
| `PORT` | ไม่ | ค่าเริ่มต้น 8080 |
| `PLATFORM_SYSTEM_WORKSPACE_ID` | ไม่ | ไม่ตั้ง แล้ว `/v1/service/admissions` ตอบ 503 |
| `GATEWAY_ASSERTION_MODE`, `GATEWAY_ASSERTION_KEY` | ไม่ | mode เป็น `off` (ค่าเริ่มต้น), `report` หรือ `enforce` ถ้าเปิดต้องมี key |
| `SENTRY_DSN`, `SENTRY_ENVIRONMENT`, `SENTRY_RELEASE` | ไม่ | ไม่ตั้ง `SENTRY_DSN` คือปิด Sentry |

## ตรวจหลังปล่อย

โดเมนของ service อยู่ใน ADR-0004 ทุกข้อในตารางเรียกได้โดยไม่ต้องมี token

| เรียก | ต้องได้ | บอกอะไร |
|---|---|---|
| `GET /healthz` | 200 `{"status":"ok"}` | process ตอบได้ ไม่ได้ตรวจฐานข้อมูล |
| `GET /readyz` | 200 `{"status":"ready"}` | ต่อฐานข้อมูลได้, migration ตรงกับโค้ดทุกรายการ, runtime role มีสิทธิ์ครบทั้งเจ็ดตาราง |
| `GET /metrics` | 401 (หรือ 403 เมื่อ `GATEWAY_ASSERTION_MODE` เป็น `enforce`) | ไม่เปิดให้คนทั่วไปอ่าน ต้องมี scope `metrics:read` |

- service และฐานข้อมูลหลับเมื่อไม่มีคนใช้ ครั้งแรกจึงช้าได้ (รอ connection ได้ถึง 20 วินาที)
  ถ้า `/readyz` ได้ 503 ครั้งแรก ให้เรียกซ้ำก่อนสรุปว่าพัง
- Railway ไม่มี healthcheck path ตามบันทึก 2026-11-03 สถานะ SUCCESS จึงไม่ได้แปลว่า `/readyz` ผ่าน ต้องเรียกเอง
- `/readyz` ไม่ได้ตรวจ JWT, gateway หรือ quota policy และไม่มี endpoint ไหนบอก commit ที่รันอยู่
- ถ้าตัวใดไม่ผ่านหลังเรียกซ้ำ ให้ดู log แล้วตัดสินใจย้อนกลับ

### เมื่อ readyz เป็น 503

คำตอบเป็น `{"status":"unavailable"}` เสมอ ไม่บอกสาเหตุ ให้ไล่ตามนี้:

1. ฐานข้อมูลเปิดอยู่ และ `DATABASE_URL` ถูกตัว
2. runtime role ไม่ใช่ superuser และไม่มี BYPASSRLS มิฉะนั้นโค้ดไม่ยอมต่อ
3. แถว namespace `data` ใน `platform_schema_migrations` ตรงกับ `MIGRATIONS` ของรุ่นที่รัน ไม่ขาดและไม่เกิน
4. runtime role มีสิทธิ์ตามรายการใน [runtime.md](runtime.md) ("After explicit migrations grant ...")

`/readyz` 503 ไม่ได้หยุด route อื่น service ยังรับคำขออยู่ ถ้าต้องหยุดรับงานต้องหยุดที่ผู้เรียกหรือหยุด service

## ย้อนกลับ (Rollback)

ยังไม่เคยมีการย้อนกลับจริงใน 22 deployments ที่บันทึกถึง 2026-11-03
ขั้นตอนนี้มาจากโค้ดและเอกสาร ยังไม่ผ่านการซ้อม **[ยังไม่ได้พิสูจน์]**

### ก่อนย้อน

1. เทียบ `src/platform_data/migrations.py` ของรุ่นที่จะกลับไปกับรุ่นที่รันอยู่
   - เหมือนกัน: ย้อนได้โดยไม่ต้องแตะฐานข้อมูล
   - ต่างกัน: หยุด แล้วอ่าน[ย้อนข้าม migration](#ย้อนข้าม-migration)
2. หยุดรับ admission ใหม่ และปิด consumer adapter ก่อน ตามกฎใน [runtime.md](runtime.md)
   ("Staged rollback and reconciliation") repo นี้ไม่มีสวิตช์สำหรับขั้นนี้ ต้องทำที่ฝั่งผู้เรียก
3. ดูว่ารุ่นเก่าขาดการป้องกันอะไรไป:

   | ย้อนไปก่อน commit | สิ่งที่หายไป |
   |---|---|
   | `d9bfd68` | การกันไม่ให้ `/v1/reservations` ปิดรายการของ service admission |
   | `f91b7f2` | `/metrics` ต้องใช้ token และการปิดหน้า docs |
   | `c74bbf3` | การตรวจ gateway ทั้งหมด แม้ยังตั้ง `GATEWAY_ASSERTION_MODE` ไว้ |

ตั้งแต่ `f2ce348` (commit ที่[อนุมานว่า](diagrams/22-dora.md)ปล่อยครั้งแรก) ถึง `6777b1d`
ไฟล์ `migrations.py` ไม่เปลี่ยนเลย การย้อนภายในช่วงนี้จึงไม่ข้าม migration

### ทาง A: กลับไป deployment ก่อนหน้าใน Railway

ใช้เมื่อต้องการกลับเร็วและไม่ต้องสร้างใหม่

1. ใน Railway เปิด service `data-api` แล้วเลือก deployment ที่จดไว้ตอนปล่อย
2. สั่ง rollback ไปที่ deployment นั้น ถ้าไม่มีให้เลือก ใช้ทาง B
3. ตรวจตัวแปรของ service แล้วทำ[ตรวจหลังปล่อย](#ตรวจหลังปล่อย)

หลักฐานที่มีคือ Railway API ตอบ `canRollback: true` ให้ deployment ช่วงหลัง
([14-backup-dr.md](diagrams/14-backup-dr.md)) ส่วนชื่อปุ่ม, ระยะเวลาที่เก็บรุ่นเก่า
และผลต่อตัวแปร **[ยังไม่ได้พิสูจน์]** ฐานข้อมูลไม่ย้อนตาม

### ทาง B: revert บน `main` แล้วปล่อยใหม่

ใช้เมื่อทาง A ใช้ไม่ได้ หรือเมื่อต้องการให้ `main` ตรงกับของที่รันอยู่

1. เปิด PR ที่ revert commit ที่มีปัญหา ห้าม revert migration ที่ apply แล้ว
2. รอ `Check` และ `CI` ผ่าน แล้ว merge
3. ทำหัวข้อ[ปล่อย](#ปล่อย)ตั้งแต่ข้อ 1

ถ้าใช้ทาง A ไปแล้ว ให้ตามด้วยทาง B มิฉะนั้นการปล่อยครั้งถัดไปจาก `main` จะเอาปัญหาเดิมกลับมา

### หลังย้อน

- `/healthz` และ `/readyz` ต้องได้ 200
- เทียบรายการ pending/expired กับบันทึกของ provider ก่อนคืนยอดใด ๆ แล้วจึงเปิดรับ admission อีกครั้ง
- จดว่าย้อนจากรุ่นไหนไปรุ่นไหน เวลาใด และเพราะอะไร (repo ยังไม่มีที่เก็บบันทึกเหตุการณ์)

## Migration

service ไม่รัน migration ตอนเริ่ม ต้องสั่งแยกจากรุ่นที่กำลังจะปล่อย หลังติดตั้งด้วย
`uv sync --frozen --all-extras` โดยให้ `DATABASE_URL` เป็นของ DDL role เฉพาะคำสั่งนี้:

```bash
python -m platform_data migrate
```

สำเร็จจะพิมพ์ `applied N data migrations` (N เป็น 0 ได้ถ้าไม่มีอะไรใหม่)
บันทึกว่าที่ผ่านมารันจากที่ไหนไม่มีใน repo **[ยังไม่ได้พิสูจน์]**

ก่อนรัน:

- ต้องมี backup ที่ลองกู้แล้ว ตอนนี้ไม่มีหลักฐานว่าฐานข้อมูลนี้มี backup **[ยังไม่ได้พิสูจน์]**
- ไม่มีคำสั่ง down migration เมื่อ apply แล้วจะย้อนด้วยเครื่องมือใน repo ไม่ได้
- ห้ามแก้ migration ที่ apply แล้ว ให้เพิ่มรายการใหม่ต่อท้ายเท่านั้น

ลำดับเมื่อรุ่นใหม่มี migration:

1. รัน migrate
2. ให้สิทธิ์ runtime role กับตารางใหม่ ตาม [runtime.md](runtime.md)
3. ปล่อยรุ่นใหม่ทันที

ระหว่างข้อ 1 ถึง 3 รุ่นเก่าจะตอบ `/readyz` 503 เพราะประวัติในฐานข้อมูลมีมากกว่าที่มันรู้จัก
และอาจมีการแจ้งเตือน uptime นี่เป็นผลที่คาดไว้

ถ้า migrate ล้มเหลว จะจบด้วย exit code 1 และข้อความกลาง ๆ ที่ไม่บอกสาเหตุ
ทุก migration ในรอบนั้นอยู่ใน transaction เดียว จึงไม่ถูกบันทึกบางส่วน ให้ตรวจ DSN, สิทธิ์ของ role,
lock ที่ค้าง (รอได้ 10 วินาที) และประวัติที่ไม่ตรง แล้วอย่าปล่อยรุ่นใหม่จนกว่าจะผ่าน

### ย้อนข้าม migration

รุ่นที่ไม่รู้จัก migration ที่ apply แล้ว จะตอบ `/readyz` 503 ตลอด และสั่ง `migrate` จากรุ่นนั้นก็ล้มเหลว

- ทางที่ควรใช้ก่อน: แก้ไปข้างหน้า คือคงรายการ migration เดิมไว้ แก้เฉพาะโค้ดที่เสีย แล้วปล่อยใหม่
- ถ้าแก้ไปข้างหน้าไม่ได้: หยุด service แล้วกู้ลงฐานข้อมูลใหม่ให้ผู้ดูแลตรวจ วิธีกู้ **[ยังไม่ได้พิสูจน์]**
- ห้าม drop ตาราง, ลบแถวใน `platform_schema_migrations` เพื่อให้ `/readyz` ผ่าน, ลบ reservation
  หรือสลับผู้เรียกไปใช้ตัวนับใน process

## ดู log

| ที่ | มีอะไร |
|---|---|
| Railway: log ของ service `data-api` | ข้อความตอนเริ่มและหยุดของ uvicorn, ข้อผิดพลาดของ configuration, บรรทัด `sentry: enabled for ...` เมื่อเปิด Sentry, บรรทัด `gateway_assertion result=...` เมื่อ gateway mode เป็น `report` หรือ `enforce` |
| Sentry: project `platform-data` | exception ที่ไม่ได้ดักไว้ มีชนิด, stack และ route แต่ไม่มีข้อความ ([ADR-0005](diagrams/08-adr/ADR-0005-sentry-no-free-text.md)) |
| `GET /metrics` | จำนวนคำขอแยกตาม route และ status ของ process ปัจจุบัน เริ่มนับใหม่ทุกครั้งที่ restart หรือหลับ |

- อย่าคาดว่าจะเห็น log รายคำขอ uvicorn ปิด access log ไว้ ส่วน core บันทึกที่ระดับ INFO
  แต่ service ไม่ได้ตั้ง logging ให้ระดับนั้น ลองในเครื่องแล้วระดับ INFO ปิดอยู่ ส่วนใน log ของ Railway **[ยังไม่ได้พิสูจน์]**
- error 500 ถูกแปลงเป็นคำตอบกลาง ๆ โดยไม่เขียนสาเหตุลง log ถ้าไม่ได้ตั้ง `SENTRY_DSN` จะไม่มีที่ให้ดูสาเหตุ
- repo ไม่ได้บันทึกคำสั่ง CLI สำหรับดู log และระยะเวลาที่เก็บ log **[ยังไม่ได้พิสูจน์]**

## ยังไม่ได้พิสูจน์

| เรื่อง | ต้องทำอะไรจึงจะปิดได้ |
|---|---|
| การย้อนกลับทั้งทาง A และ B | ซ้อมหนึ่งครั้ง แล้วจดขั้นตอน, เวลาที่ใช้ และผลต่อตัวแปร |
| Railway สร้างจาก `Dockerfile` หรือ Railpack | ดู build log ของ deployment ล่าสุด |
| วิธีแตกไฟล์และผูกโฟลเดอร์กับ service ก่อน `railway up --ci` | จดคำสั่งเต็มตอนปล่อยครั้งถัดไป |
| ที่ที่ใช้รัน migration จริง | จดตอนรันครั้งถัดไป |
| backup และการกู้ฐานข้อมูล, RTO และ RPO | ดูคำถามค้างใน [14-backup-dr.md](diagrams/14-backup-dr.md) และลองกู้ |
| log รายคำขอ, วิธีดู log ด้วย CLI และระยะเวลาเก็บ | เรียก route หนึ่งครั้งแล้วดู log ใน Railway |
| commit ที่รันอยู่ตอนนี้ และค่าของ Railway หลัง 2026-11-03 | ดูใน Railway แล้วเทียบกับที่จดไว้ |

## ที่มา

`Dockerfile`, `pyproject.toml`, `.github/workflows/`, `src/platform_data/` (`__main__.py`, `app.py`,
`migrations.py`, `gateway.py`, `_sentry.py`), platform-backend-core ตาม commit ที่ตรึงใน `uv.lock`
(`http.py`, `db.py`, `migrations.py`, `auth.py`), [runtime.md](runtime.md) และ
[16-deployment.md](diagrams/16-deployment.md)
