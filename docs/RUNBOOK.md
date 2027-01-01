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
| เพิ่งปล่อยแล้วพัง และไม่ได้รัน migration เพิ่ม | [ย้อนกลับ](#ย้อนกลับ-rollback) |
| เพิ่งปล่อยแล้วพัง และรัน migration ใหม่ไปแล้ว | [Migration](#migration) ก่อน อย่าเพิ่งย้อน |
| `/readyz` 503 (ไม่ว่า `/healthz` จะ 200 หรือ 503) | [เมื่อ readyz เป็น 503](#เมื่อ-readyz-เป็น-503) |
| process ไม่ขึ้น | [ดู log](#ดู-log) |
| 401 ทุก route, 429 จาก debt, admission ค้าง | [21-incident-response.md](diagrams/21-incident-response.md) |

## ปล่อย

ปล่อยด้วยมือจาก CLI ไม่มี workflow ไหนปล่อยให้ และ CI ไม่ได้กั้นการปล่อย ผู้ปล่อยจึงต้องดูผล CI เอง

1. เลือก commit บน `main` ที่จะปล่อยหนึ่งตัว แล้วใช้ SHA เต็มตัวเดียวกันนี้ทุกขั้น ทั้งดูผล CI, รัน migration
   และทำไฟล์ปล่อย (เรียกว่า `RELEASE_SHA`) workflow `Check` กับ `CI` ของ SHA นี้ต้องผ่านทั้งคู่
   ตรวจซ้ำในเครื่องได้ด้วย `bash scripts/check.sh` (ไม่รวมเทสต์ที่ใช้ PostgreSQL ซึ่งรันใน `Check`)
2. จดจุดย้อนกลับ คือ ID ของ deployment ที่ใช้อยู่ คู่กับ SHA ที่ deployment **นั้น**รัน (ไม่ใช่ `RELEASE_SHA`)
   หา SHA จากบันทึกการปล่อยครั้งก่อน ถ้าไม่มีให้เขียนว่าไม่ทราบ ต้องจดเอง เพราะ deployment จาก CLI ไม่มี commit SHA ติดไป
   ([22-dora.md](diagrams/22-dora.md))
   จดค่า[ตัวแปรของ service](#ตัวแปรของ-service) ที่ใช้อยู่ไว้ในที่ส่วนตัวด้วย (ไม่ใช่ใน repo) บันทึกนี้บอกได้แค่ค่าของ deployment เก่า
   ใช้แทนค่าปัจจุบันของ production ตอนย้อนไม่ได้
3. เตรียมไฟล์จาก `RELEASE_SHA` ก่อนแตะฐานข้อมูล รันใน repo:

   ```bash
   RELEASE_DIR="$(mktemp -d)" &&
     mkdir "$RELEASE_DIR/migrate" "$RELEASE_DIR/deploy" &&
     git archive --output="$RELEASE_DIR/release.tar" "$RELEASE_SHA" &&
     tar -xf "$RELEASE_DIR/release.tar" -C "$RELEASE_DIR/migrate" &&
     tar -xf "$RELEASE_DIR/release.tar" -C "$RELEASE_DIR/deploy"
   ```

   ใช้ `migrate` รัน migration และใช้ `deploy` ปล่อย ทั้งคู่มาจากไฟล์เดียวกัน migration ที่ apply จึงตรงกับรุ่นที่ปล่อย
   ห้ามใช้โฟลเดอร์ทำงานแทน แม้ checkout SHA นั้นแล้ว เพราะการแก้ที่ยังไม่ commit ยังค้างอยู่ได้
   แยกสองโฟลเดอร์เพื่อไม่ให้ `.venv` ติดไปกับการปล่อย ห้ามแก้ไฟล์ในทั้งสองโฟลเดอร์ ถ้าคำสั่งใดล้มเหลวให้หยุด
4. **ก่อนรัน migration** ต้องผ่านทั้งสามเรื่องต่อไปนี้ ถ้าเรื่องใดไม่ผ่านหรือยืนยันไม่ได้ ห้ามรัน migration และห้ามปล่อย
   (มีข้อยกเว้นเดียว คือทาง B ที่เขียนไว้ท้ายเรื่องที่สาม)

   **CLI ปล่อยได้จริง:** ในโฟลเดอร์ `deploy` ดูให้แน่ว่า Railway CLI ใช้งานได้, login ด้วยบัญชีที่มีสิทธิ์ปล่อย
   และเป้าหมายที่ CLI จะใช้จากโฟลเดอร์นี้คือ project `platform-data`, service `data-api`, environment `production`
   repo บันทึกไว้แค่ `git archive main` กับ `railway up --ci` ไม่มีวิธีผูกโฟลเดอร์กับ project/service
   หรือตัวเลือกสำหรับระบุเป้าหมาย **[ยังไม่ได้พิสูจน์]** ต้องหาคำตอบให้ได้ตอนนี้ ไม่ใช่หลัง migration
   เพราะถ้า migrate แล้วปล่อยไม่ได้ รุ่นเก่าจะค้างที่ `/readyz` 503

   **เป้าหมายและตัวแปรถูกต้อง:** ยืนยันใน Railway ว่ากำลังดู project `platform-data`, service `data-api`,
   environment `production` แล้วตรวจว่ามี[ตัวแปร](#ตัวแปรของ-service)ครบ และตรวจ**ค่า**ที่ deployment ใหม่จะใช้จริง
   Railway เก็บการแก้ตัวแปรไว้ได้โดยยังไม่ปล่อย (staged changes) ค่าใหม่จึงอาจต่างจากที่ service ใช้อยู่
   ถ้าต่างโดยไม่ได้ตั้งใจ หรือยืนยันไม่ได้ ห้ามรัน migration และห้ามปล่อย
   จด host และชื่อฐานข้อมูลใน `DATABASE_URL` ที่จะใช้จริงไว้ในที่ส่วนตัว ต่อไปเรียกว่า "ฐานข้อมูลเป้าหมาย"

   **ตรวจหลังปล่อยได้:** ดูว่ามี[ทางเรียกด้วย token](#ตรวจหลังปล่อย) (ส่วนที่ 2) ที่ใช้ได้ ถ้าไม่มี ห้ามรัน migration และห้ามปล่อย
   การมี route อย่างเดียวยังไม่พอ ต้องเรียกส่วนที่ 2 กับ deployment ที่ใช้อยู่ให้ผ่านก่อน
   ถ้าค่า `JWT_*` หรือ `GATEWAY_ASSERTION_*` ที่จะใช้ต่างจากค่าที่ใช้อยู่ หรือ deployment ที่ใช้อยู่เสียจนเรียกไม่ได้
   ผลนั้นใช้แทนไม่ได้ ต้องยืนยันว่าค่า JWT ใหม่ตรงกับผู้ออก token และเมื่อ mode เป็น `enforce`
   ว่า gateway ส่ง `X-Gateway-Assertion` ที่เซ็นด้วย key เดียวกับค่าใหม่ ถ้ายืนยันไม่ได้ ห้ามรัน migration และห้ามปล่อย
   ยกเว้นเมื่อมาจาก[ทาง B](#ทาง-b-revert-บน-main-แล้วปล่อยใหม่) ของการย้อนกลับ: ไม่มีทางเรียกก็ปล่อยต่อได้
   แต่ต้องหยุดรับ admission ไว้จนกว่าส่วนที่ 2 จะผ่าน เงื่อนไขอื่นในข้อนี้ยังใช้ครบ
5. เทียบ migration ของ `RELEASE_SHA` กับฐานข้อมูลเป้าหมาย ด้วยวิธีใน[ก่อนย้อน](#ก่อนย้อน)ข้อ 1 โดยใช้โฟลเดอร์ `migrate`
   ถ้ารุ่นนี้มีรายการที่ฐานข้อมูลยังไม่มี ทำหัวข้อ [Migration](#migration) จนให้สิทธิ์ runtime role เสร็จ แล้วกลับมาทำข้อ 6
6. ดูซ้ำว่าตัวแปรที่จะใช้และเป้าหมายของ CLI ยังเหมือนที่ตรวจในข้อ 4 แล้วปล่อยจากโฟลเดอร์ `deploy`
   (ใช้ SHA แทนชื่อ `main` ที่ ADR-0004 บันทึกไว้ เพราะ `main` อาจเลื่อนไปแล้วหลังดูผล CI):

   ```bash
   (cd "$RELEASE_DIR/deploy" && railway up --ci)
   ```

7. จด ID ของ deployment ใหม่คู่กับ `RELEASE_SHA` และเวลา เก็บไว้เป็นจุดย้อนกลับของครั้งถัดไป
8. ทำ[ตรวจหลังปล่อย](#ตรวจหลังปล่อย)ทันที และดูว่า deployment ที่ใช้งานอยู่ใน `production` คือ ID ที่เพิ่งจด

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

โดเมนของ service อยู่ใน ADR-0004 ต้องผ่านทั้งสองส่วน

**ส่วนที่ 1: เรียกโดยไม่มี token**

| เรียก | ต้องได้ | บอกอะไร |
|---|---|---|
| `GET /healthz` | 200 `{"status":"ok"}` | process ตอบได้ ไม่ได้ตรวจฐานข้อมูล |
| `GET /readyz` | 200 `{"status":"ready"}` | ต่อฐานข้อมูลได้, migration ตรงกับโค้ดทุกรายการ, runtime role มีสิทธิ์ครบทั้งเจ็ดตาราง |
| `GET /metrics` | 401 (หรือ 403 เมื่อ `GATEWAY_ASSERTION_MODE` เป็น `enforce`) | คนนอกอ่านไม่ได้ แต่ 403 จาก gateway ไม่ได้พิสูจน์ว่า route ยังตรวจ scope ต้องดูส่วนที่ 2 ด้วย |

**ส่วนที่ 2: เรียกด้วย token จริง**

ส่วนที่ 1 ผ่านได้แม้ `JWT_ISSUER`, `JWT_AUDIENCE` หรือ `JWT_JWKS_URL` ผิด จึงต้องเรียก route ที่อ่านอย่างเดียว
ด้วย workspace JWT ที่มี scope `documents:read` และ**ไม่มี** `metrics:read`

เลือกทางเรียกก่อน อย่าถือว่า gateway มี route ให้ service นี้ เอกสารใน repo บันทึก route `platform-data`
ของ platform-api-gateway ที่ commit `4a31ff5` แต่ผู้ตรวจ PR รายงานว่าถูกถอดใน `e85b02b`
ให้ดู `routes.json` ของรุ่นที่ gateway รันอยู่:

| สภาพ | ทางเรียก |
|---|---|
| gateway มี route `platform-data` | ที่ gateway เรียก `/v1/platform-data/v1/documents?q=healthcheck&limit=1` และ `/v1/platform-data/metrics` แทน path ในตารางถัดไป |
| ไม่มี route และ `GATEWAY_ASSERTION_MODE` เป็น `off` หรือ `report` | เรียกโดเมนของ service ตรงด้วย token เดียวกัน พิสูจน์ค่า JWT และ scope ได้ แต่ไม่ได้พิสูจน์ทางผ่าน gateway หรือ key |
| ไม่มี route และ mode เป็น `enforce` | เรียกไม่ได้ทั้งสองทาง ห้ามปล่อยจนกว่าจะคืน route และห้ามปิด `enforce` เพื่อให้ตรวจผ่าน |

ข้อยกเว้นคือการย้อนกลับ (ทาง A หรือ B) เมื่อไม่มีทางเรียก: ย้อนได้ถ้าผ่าน[ก่อนย้อน](#ก่อนย้อน)ครบ แล้วทำส่วนที่ 1
แต่ให้ถือว่ายังตรวจไม่ครบ และห้ามเปิดรับ admission จนกว่าส่วนที่ 2 จะผ่าน

| เรียก | ต้องได้ | ถ้าไม่ได้ |
|---|---|---|
| `GET /v1/documents?q=healthcheck&limit=1` | 200 และมี `items`, `limit`, `offset` (`items` ว่างได้) | 404 จาก gateway คือไม่มี route ไม่ได้แปลว่า service พัง, 401 คือ token หรือค่า JWT ไม่ตรง, 403 `forbidden` คือ scope ไม่พอ, 403 `gateway_required` คือคำขอไม่ได้ผ่าน gateway หรือ key ไม่ตรง |
| `GET /metrics` | 403 `{"detail":"forbidden"}` จากตัว service | 200 คือ route เลิกตรวจ scope แล้ว ให้ถือว่าไม่ผ่าน, 403 `gateway_required` ยังสรุปไม่ได้ |

ใช้ workspace สำหรับทดสอบ เพราะคำตอบมีเนื้อหาเอกสาร และอย่าบันทึก token หรือคำตอบลง log หรือ PR
ที่อยู่ของ gateway และวิธีขอ token ไม่อยู่ใน repo นี้ **[ยังไม่ได้พิสูจน์]** ถ้ายังเรียกไม่ได้
ให้ถือว่าการปล่อยยังตรวจไม่ครบ

**อ่านผล**

- service และฐานข้อมูลหลับเมื่อไม่มีคนใช้ ครั้งแรกจึงช้าได้ (รอ connection ได้ถึง 20 วินาที)
  ถ้า `/readyz` ได้ 503 ครั้งแรก ให้เรียกซ้ำก่อนสรุปว่าพัง
- Railway ไม่มี healthcheck path ตามบันทึก 2026-11-03 สถานะ SUCCESS จึงไม่ได้แปลว่า `/readyz` ผ่าน ต้องเรียกเอง
- ทั้งสองส่วนไม่ได้ตรวจ quota policy หรือ service admission และไม่มี endpoint ไหนบอก commit ที่รันอยู่
- ถ้าตัวใดไม่ผ่านหลังเรียกซ้ำ ให้ดู log แล้วตัดสินใจย้อนกลับ

### เมื่อ readyz เป็น 503

ดูเนื้อคำตอบก่อน

ถ้าเป็นข้อความล้วน `Service Unavailable` คือ uvicorn ปฏิเสธเพราะเต็มขีดจำกัด 64 (`limit_concurrency`)
ก่อนถึงโค้ดที่ตรวจความพร้อม route อื่นรวมถึง `/healthz` ก็ได้ 503 แบบนี้ได้ จึงยังสรุปเรื่องฐานข้อมูลหรือ migration ไม่ได้
ให้ลดคำขอที่ผู้เรียก รอให้งานค้างจบ แล้วเรียกซ้ำ ถ้ายังเต็มอยู่ให้หาผู้เรียกที่เปิด connection ค้าง

ถ้าเป็น `{"status":"unavailable"}` คือการตรวจความพร้อมไม่ผ่าน คำตอบไม่บอกสาเหตุ ให้ไล่ตามนี้:

1. ฐานข้อมูลเปิดอยู่ และ `DATABASE_URL` ถูกตัว
2. runtime role ไม่ใช่ superuser และไม่มี BYPASSRLS มิฉะนั้นโค้ดไม่ยอมต่อ
3. แถว namespace `data` ใน `platform_schema_migrations` ตรงกับ `MIGRATIONS` ของรุ่นที่รัน ไม่ขาดและไม่เกิน
4. runtime role มีสิทธิ์ตามรายการใน [runtime.md](runtime.md) ("After explicit migrations grant ...")

`/readyz` 503 แบบ JSON ไม่ได้หยุด route อื่น service ยังรับคำขออยู่ ถ้าต้องหยุดรับงานต้องหยุดที่ผู้เรียกหรือหยุด service

## ย้อนกลับ (Rollback)

ยังไม่เคยมีการย้อนกลับจริงใน 22 deployments ที่บันทึกถึง 2026-11-03
ขั้นตอนนี้มาจากโค้ดและเอกสาร ยังไม่ผ่านการซ้อม **[ยังไม่ได้พิสูจน์]**

### ก่อนย้อน

1. เทียบ migration ของรุ่นที่จะกลับไปกับ**ประวัติในฐานข้อมูลจริง** อย่าเทียบแค่กับรุ่นที่รันอยู่
   เพราะ migration อาจรันไปแล้วก่อนการปล่อยที่ล้มเหลว

   ในฐานข้อมูล:

   ```sql
   SELECT version, checksum FROM platform_schema_migrations WHERE namespace = 'data' ORDER BY version;
   ```

   ในรุ่นที่จะกลับไป ให้แตกไฟล์ของ SHA นั้นลงโฟลเดอร์ว่างด้วย `git archive` แบบเดียวกับ[ปล่อย](#ปล่อย)ข้อ 3
   (ไม่ใช่ checkout ในโฟลเดอร์ทำงาน) แล้วรันจาก repo โดยให้ `CHECK_DIR` เป็นโฟลเดอร์นั้น
   (ถ้ามาจาก[ปล่อย](#ปล่อย)ข้อ 5 คือ `$RELEASE_DIR/migrate`) คำสั่ง git ในข้อถัดไปต้องรันใน repo เพราะโฟลเดอร์ที่แตกไฟล์ไม่มีประวัติ git:

   ```bash
   (cd "${CHECK_DIR:?}" &&
     uv sync --frozen --all-extras &&
     .venv/bin/python -c "from platform_data.migrations import MIGRATIONS; [print(m.version, m.checksum) for m in MIGRATIONS]")
   ```

   - version และ checksum ตรงกันทุกแถว ไม่ขาดไม่เกิน: ย้อนได้โดยไม่ต้องแตะฐานข้อมูล
   - ต่างกันแม้แถวเดียว: หยุด แล้วอ่าน[ย้อนข้าม migration](#ย้อนข้าม-migration)
2. หยุดรับ admission ใหม่ และปิด consumer adapter ก่อน ตามกฎใน [runtime.md](runtime.md)
   ("Staged rollback and reconciliation") repo นี้ไม่มีสวิตช์สำหรับขั้นนี้ ต้องทำที่ฝั่งผู้เรียก
3. รุ่นที่จะกลับไปต้องมี commit `d9bfd68` อยู่ในประวัติ ตรวจด้วย `git merge-base --is-ancestor d9bfd68 <SHA>`
   (exit code 0 คือมี) ถ้าไม่มีหรือไม่รู้ SHA ของ deployment นั้น ห้ามใช้ทาง A ให้เลือกรุ่นอื่นหรือใช้ทาง B
   รุ่นก่อนหน้านั้นขาดการป้องกันอย่างน้อยหนึ่งข้อ
   การมี commit ในประวัติยังไม่พอ เพราะ commit หลังจากนั้นอาจ revert ออกไปแล้ว ให้อ่าน
   `git diff d9bfd68 <SHA> -- src/platform_data tests/runtime` และยืนยันว่า SHA ที่จะกลับไปยังมีครบทุกข้อในตาราง
   ถ้ายืนยันไม่ได้ ห้ามใช้ทาง A:

   | commit (ทั้งหมดอยู่ในประวัติของ `d9bfd68`) | การป้องกันที่หายไปถ้าไม่มี |
   |---|---|
   | `869305b` | การไม่ส่งข้อความใน exception ซึ่งมีข้อมูลส่วนตัวหรือความลับไป Sentry ([ADR-0005](diagrams/08-adr/ADR-0005-sentry-no-free-text.md)) |
   | `c74bbf3` | การตรวจ gateway ทั้งหมด แม้ยังตั้ง `GATEWAY_ASSERTION_MODE` ไว้ |
   | `f91b7f2` | `/metrics` ต้องใช้ token และการปิดหน้า docs |
   | `d9bfd68` | การกันไม่ให้ `/v1/reservations` ปิดรายการของ service admission |

ตั้งแต่ `f2ce348` (commit ที่[อนุมานว่า](diagrams/22-dora.md)ปล่อยครั้งแรก) ถึง `6777b1d`
ไฟล์ `migrations.py` ไม่เปลี่ยนเลย แต่ยังต้องเทียบกับฐานข้อมูลจริงตามข้อ 1 ทุกครั้ง

### ทาง A: กลับไป deployment ก่อนหน้าใน Railway

ใช้เมื่อต้องการกลับเร็วและไม่ต้องสร้างใหม่

1. ใน Railway เปิด service `data-api` แล้วเลือก deployment ที่จดไว้ตอนปล่อย
2. **ก่อนสั่ง rollback** เทียบตัวแปรที่ deployment นั้นจะนำกลับมา กับค่าที่ production ใช้จริงอยู่ตอนนี้
   ต้องรู้ทั้งสองชุด ห้ามเอาค่าที่จดไว้ตอนปล่อยมาแทนค่าปัจจุบัน เพราะค่าอาจเปลี่ยนหลังจากนั้น
   ดูโดยเฉพาะ `DATABASE_URL` ซึ่งถ้าเป็นค่าเก่าอาจพาการเขียนจริงไปฐานข้อมูลอื่น รวมถึง `JWT_*`,
   `GATEWAY_ASSERTION_*`, `PLATFORM_SYSTEM_WORKSPACE_ID` และ `SENTRY_*`
   ถ้าต่างกัน หรือยืนยันไม่ได้ว่าเหมือนกัน ห้ามใช้ทาง A ให้ใช้ทาง B
3. สั่ง rollback ไปที่ deployment นั้น ถ้าไม่มีให้เลือก ใช้ทาง B
4. ตรวจตัวแปรที่ใช้จริงอีกครั้ง แล้วทำ[ตรวจหลังปล่อย](#ตรวจหลังปล่อย)

หลักฐานที่มีคือ Railway API ตอบ `canRollback: true` ให้ deployment ช่วงหลัง
([14-backup-dr.md](diagrams/14-backup-dr.md)) ส่วนชื่อปุ่ม, ระยะเวลาที่เก็บรุ่นเก่า
และผลต่อตัวแปร **[ยังไม่ได้พิสูจน์]** ฐานข้อมูลไม่ย้อนตาม

เรื่องตัวแปร ให้คิดไว้ก่อนว่าจะกลับเป็นชุดของ deployment เก่า ตาม
[เอกสาร Railway](https://docs.railway.com/deployments/deployment-actions#rollback) ที่ผู้ตรวจอ้างถึง
ส่วน [21-incident-response.md](diagrams/21-incident-response.md) เขียนไว้ตรงข้าม จึงต้องดูค่าจริงทุกครั้ง

### ทาง B: revert บน `main` แล้วปล่อยใหม่

ใช้เมื่อทาง A ใช้ไม่ได้ หรือเมื่อต้องการให้ `main` ตรงกับของที่รันอยู่

1. เปิด PR ที่ revert commit ที่มีปัญหา ห้าม revert migration ที่ apply แล้ว
   PR นี้ต้องคงพฤติกรรมและเทสต์ของการป้องกันทุกข้อในตาราง[ก่อนย้อน](#ก่อนย้อน)ข้อ 3 ไว้
   การ revert commit อื่นก็ลบออกได้ เช่น merge commit `9a880bd` พา `d9bfd68` เข้ามา
   ถ้าคงไว้ไม่ได้ ห้าม revert ให้แก้ไปข้างหน้า
2. รอ `Check` และ `CI` ผ่าน แล้ว merge
3. ทำหัวข้อ[ปล่อย](#ปล่อย)ตั้งแต่ข้อ 1

ถ้าใช้ทาง A ไปแล้ว ให้ตามด้วยทาง B มิฉะนั้นการปล่อยครั้งถัดไปจาก `main` จะเอาปัญหาเดิมกลับมา

### หลังย้อน

- [ตรวจหลังปล่อย](#ตรวจหลังปล่อย)ต้องผ่านทั้งสองส่วน
- เทียบรายการ pending/expired กับบันทึกของ provider ก่อนคืนยอดใด ๆ
- ก่อนเปิดรับ admission อีกครั้ง ถ้าระบบใช้ service admission:
  1. `PLATFORM_SYSTEM_WORKSPACE_ID` ต้องมีและเป็นค่าที่ผู้เรียกใช้อยู่ ถ้าไม่มี service ยังขึ้นและ `/readyz` ผ่าน
     แต่ admission ตอบ 503
  2. ให้ผู้เรียกตัวจริงส่ง `POST /v1/service/admissions` หนึ่งรายการใน workspace ทดสอบ
     ใช้หน่วยน้อยที่สุดและ `idempotency_key` ใหม่ ต้องได้ 200 และ `status` เป็น `reserved`
  3. ปิดรายการนั้นด้วย `POST /v1/service/admissions/{id}/release` ก่อนหมดอายุ ต้องได้ `released`
     โดยไม่เรียก provider การทดสอบนี้เขียนข้อมูลจริงและกันโควตาไว้ชั่วคราว
  4. ผ่านครบแล้วจึงเปิดรับงานจริง
- จดว่าย้อนจากรุ่นไหนไปรุ่นไหน เวลาใด และเพราะอะไร (repo ยังไม่มีที่เก็บบันทึกเหตุการณ์)

## Migration

service ไม่รัน migration ตอนเริ่ม ต้องสั่งแยก ให้รันจากโฟลเดอร์ `migrate` ที่เตรียมไว้ใน[ปล่อย](#ปล่อย)ข้อ 3 เท่านั้น
ถ้า apply SQL ที่ต่างจากรุ่นที่ปล่อย checksum จะไม่ตรงและ `/readyz` จะ 503 ตลอด
ให้ `DATABASE_URL` เป็นของ DDL role เฉพาะคำสั่ง `migrate`:

```bash
(cd "$RELEASE_DIR/migrate" &&
  uv sync --frozen --all-extras &&
  .venv/bin/python -m platform_data migrate)
```

สำเร็จจะพิมพ์ `applied N data migrations` (N เป็น 0 ได้ถ้าไม่มีอะไรใหม่)
บันทึกว่าที่ผ่านมารันจากที่ไหนไม่มีใน repo **[ยังไม่ได้พิสูจน์]**

ก่อนรัน:

- ต้องผ่าน[ปล่อย](#ปล่อย)ข้อ 4 ครบแล้ว รวมถึงการตรวจ CLI และ `DATABASE_URL` ของ DDL role ต้องชี้ไปที่ฐานข้อมูลเป้าหมายตัวเดียวกัน
  ถ้า host ต่างกัน (เช่น ตัวหนึ่งผ่าน pooler) ต้องยืนยันว่าเป็นฐานข้อมูลเดียวกัน ถ้ายืนยันไม่ได้ ห้ามรัน
- ต้องมี backup ที่ลองกู้แล้ว ตอนนี้ไม่มีหลักฐานว่าฐานข้อมูลนี้มี backup **[ยังไม่ได้พิสูจน์]**
- ไม่มีคำสั่ง down migration เมื่อ apply แล้วจะย้อนด้วยเครื่องมือใน repo ไม่ได้
- ห้ามแก้ migration ที่ apply แล้ว ให้เพิ่มรายการใหม่ต่อท้ายเท่านั้น

ลำดับเมื่อรุ่นใหม่มี migration:

1. รัน migrate
2. ให้สิทธิ์ runtime role กับตารางใหม่ ตาม [runtime.md](runtime.md)
3. กลับไปทำ[ปล่อย](#ปล่อย)ข้อ 6 ทันที ซึ่งเป็นจุดเดียวที่สั่งปล่อย (ปล่อยครั้งเดียว)

ระหว่างข้อ 1 ถึง 3 รุ่นเก่าจะตอบ `/readyz` 503 เพราะประวัติในฐานข้อมูลมีมากกว่าที่มันรู้จัก
และอาจมีการแจ้งเตือน uptime นี่เป็นผลที่คาดไว้
ถ้าข้อ 3 ล้มเหลว (เช่น build ไม่ผ่าน) ให้แก้แล้วปล่อยไปข้างหน้า ตาม[ย้อนข้าม migration](#ย้อนข้าม-migration)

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
| วิธีผูกโฟลเดอร์กับ service และดูเป้าหมายของ CLI ก่อน `railway up --ci` | จดคำสั่งเต็มตอนปล่อยครั้งถัดไป |
| การตรวจด้วย token จริง และ route ใน gateway ปัจจุบัน | ดู `routes.json` ของรุ่นที่ gateway รันอยู่, จดวิธีขอ token ทดสอบไว้ในที่ที่ไม่ใช่ public แล้วลองเรียก |
| ที่ที่ใช้รัน migration จริง | จดตอนรันครั้งถัดไป |
| backup และการกู้ฐานข้อมูล, RTO และ RPO | ดูคำถามค้างใน [14-backup-dr.md](diagrams/14-backup-dr.md) และลองกู้ |
| log รายคำขอ, วิธีดู log ด้วย CLI และระยะเวลาเก็บ | เรียก route หนึ่งครั้งแล้วดู log ใน Railway |
| commit ที่รันอยู่ตอนนี้ และค่าของ Railway หลัง 2026-11-03 | ดูใน Railway แล้วเทียบกับที่จดไว้ |

## ที่มา

`Dockerfile`, `pyproject.toml`, `.github/workflows/`, `src/platform_data/` (`__main__.py`, `app.py`,
`migrations.py`, `gateway.py`, `_sentry.py`), platform-backend-core ตาม commit ที่ตรึงใน `uv.lock`
(`http.py`, `db.py`, `migrations.py`, `auth.py`), [runtime.md](runtime.md) และ
[16-deployment.md](diagrams/16-deployment.md)
