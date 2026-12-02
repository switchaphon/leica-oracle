# <PM window> ถึงทุกหน้าต่างใต้ <PM window>: night shift คืน <วันที่> · Un นอนแล้ว · ทำใบให้ ready to ship ให้มากที่สุด

**คำสั่งของ Un** (หน้าต่าง <PM window> <วันที่ เวลา>): "<คำของ Un ตรงตัว>"

อ่านต่อจากกติกาประจำของ project: <ไฟล์กติกาหน้าต่างของ project> · ข้อในไฟล์นี้ชนะสำหรับคืนนี้
sprint คืนนี้: <ชื่อ active sprint> · token `<key>` · PM คือหน้าต่าง `<PM window>` · จบ <HH:MM> · compact ที่ <compact at>
ชื่อไฟล์ outbox ใช้รูปของ project เช่น `ψ/outbox/2026-12-03_01-40_720-to-786-pm_ready.md` (วันที่และเวลาตอนเขียน · เลขใบ · เลข PM · เรื่อง)

## เป้าหมาย

- **ready to ship** = โค้ดครบ · test แดงก่อนแล้วเขียว · gate ของ project ผ่าน · codex review ได้ APPROVE · บรรทัด `!` ทุกตัวที่ใบต้องใช้
  (push, release, บล็อกตรวจ dev) ซ้อมแล้ว ส่ง PM ตรวจเป็นไฟล์ และได้ PASS แล้วก่อนส่ง READY · Un รันตอนเช้า ·
  sha256 ในบรรทัดตรึงเนื้อไฟล์ที่ PM ตรวจไว้
- ถึง ready to ship แล้ว: ส่งรายงาน READY (หัวข้อ "จบงาน") แล้วรออยู่ในหน้าต่าง **ไม่ทำ rrr ไม่ปิดหน้าต่าง** PM จอดหน้าต่างไว้
  ตอนเช้า Un รันบรรทัดในหน้าต่างนี้ได้เลยโดยไม่ต้อง resume

## คำถามและคำตัดสิน

- ข้อที่ design ตอบได้ (เอกสารออกแบบ ADR คำตัดสินเดิมในใบ) ตัดสินเองตามคำสั่งของ Un ข้างบน แล้วจดใน `<หลักฐาน>/decisions.md`
  (เรื่อง ตัดสิน เหตุผล ทางที่ไม่เลือก)
- ข้อที่ design ไม่ตอบ หรือแตะงานของหน้าต่างอื่น: เขียนไฟล์ถึง PM ใน outbox (ทางเลือก ผลของแต่ละทาง ทางที่แนะนำ) แล้วทิ้งบรรทัด `รอ PM:`
  ตามหัวข้อ "ส่งถึง PM" ระหว่างรอทำส่วนอื่นต่อได้ · คืนนี้ PM ตัดสินแทน Un และจดให้ Un อ่านตอนเช้า (Un กลับคำได้)
- คืนนี้ไม่ถาม Un บนจอ

## ยังเป็นของ Un

- push, merge, tag, release, ลบ worktree หรือ branch, งานบนเครื่องหรือ environment ที่ใช้ร่วมกัน และทุกอย่างที่ย้อนไม่ได้: เตรียมเป็นบรรทัด `!`
  เป็นไฟล์ แล้วทิ้ง `รอ PM: ตรวจบรรทัด ... · <path>` · Un รันตอนเช้า · หลังส่งบรรทัดแล้วห้ามขยับ HEAD ที่บรรทัดชี้

## Codex

- implement ผ่าน codex-wp เท่านั้น: `run` ใส่ `--model gpt-6.1-sol --effort high` · `check` ใส่ `--model gpt-6.1-sol` · อ่านทุก diff ก่อน `verify` และ `done`
- fleet รัน Codex พร้อมกันได้ 3 ตัว: exit 11 รอแล้วลองใหม่ · HOLD, UNAVAILABLE หรือ preflight หยุด: ใช้ Sonnet แทนโดยติดป้าย FALLBACK และจดในหลักฐาน
- **codex review** หลัง WP สุดท้าย verify ผ่าน: `codex-wp check --model gpt-6.1-sol` ได้ GO แล้วรันใน checkout ของ branch ใบนี้
  `codex exec review --base <base> -m gpt-6.1-sol -c model_reasoning_effort="high" -o <หลักฐาน>/codex-review.md > <หลักฐาน>/codex-review.log 2>&1`
  (ไฟล์ `.md` มีแค่ข้อสรุปและข้อที่เจอ ส่วน log ยาวหลายร้อยบรรทัด เปิดเมื่อจำเป็น · หัว log ต้องขึ้น `model: gpt-6.1-sol` และ `sandbox: read-only`) ·
  P0 หรือ P1 = REDO (WP ใหม่ แล้ว review ซ้ำ) · P2 = แก้ หรือจดเหตุผลที่ไม่แก้ใน `decisions.md` · P3 จดไว้ ·
  ไม่มี P0 หรือ P1 และทุก P2 มีคำตอบแล้ว = APPROVE · BUSY (exit 11) รอแล้วลองใหม่ · HOLD หรือ UNAVAILABLE ใช้ Sonnet reviewer ติดป้าย FALLBACK

## context และ state

- เขียน `<หลักฐาน>/state.md` ใหม่ทุกครั้งที่จบหนึ่งขั้น: ชื่อหน้าต่างนี้ · PM window · path ของ brief และไฟล์ goal นี้ · ใบ · branch และ HEAD ·
  ทำอะไรเสร็จแล้ว · ขั้นต่อไป · คำถามที่ค้าง · run id ของ codex-wp · บรรทัด `!` ที่ส่ง PM แล้วและผลตรวจ
- PM สั่ง `/compact` หน้าต่างที่ context ถึง <compact at> ได้ทุกเมื่อที่หน้าต่างว่าง หลัง compact อ่าน `state.md` และ `decisions.md` ก่อนทำต่อ
- ได้ข้อความ `checkpoint` จาก PM: เขียน `state.md` แล้วหยุดที่จุดจบขั้นถัดไป เพื่อให้ PM compact ได้

## quota และเครื่อง

- ก่อน fan out agent หรือ retro แบบลึก: `python3 -I ~/.claude/skills/night-shift/scripts/quota_budget.py --key <key>` ถ้าได้ OVER ทำเองในหน้าต่างหรือเลื่อนไป
- ตอบสั้น อย่า fan out เกินจำเป็น · gate หนัก (test ทั้ง repo, build, docker) รันทีละตัว อ่าน `uptime` ก่อน ใช้ `nice -n 10` และ `--maxWorkers=2`
- ได้ข้อความ `PAUSE` จาก PM: จบขั้นที่ทำอยู่ เขียน `state.md` ตอบ "paused" แล้วรอ · ได้ `RESUME` ทำต่อ

## ส่งถึง PM (กติกาของ Un ข้อ 3-6)

- ระหว่างทาง ไม่จำเป็นไม่ต้องคุยกับหน้าต่างอื่น และไม่ส่งข้อความหาหน้าต่าง PM (ห้าม `maw hey` หรือ hey-window ไปหา PM)
- ถ้าจำเป็นจริง ๆ: เขียนเรื่องเป็นไฟล์ outbox แล้วจบ turn ด้วย **บรรทัดสุดท้ายรูปเดียว** แล้วรอ PM มาดูจอเอง (PM peek ทุก 20 นาที):
  - `รอ PM: <เรื่อง> · <path>` คำถาม คำขอ หรือบรรทัด `!` ที่ขอให้ตรวจ
  - `รอ Un: <เรื่อง> · <path>` สิ่งที่ Un ต้องทำหรือตัดสินเอง
  - `READY <ใบ> · <path> · รอ Un` ถึง ready to ship แล้ว
  - `BLOCKED <ใบ> · <เหตุ> · <path>` ไปต่อไม่ได้
- PM ตอบในหน้าต่างนี้ (ข้อความ `PAUSE` `RESUME` `checkpoint` และคำตอบก็มาจาก PM) · รายงานกลับหน้าต่าง PM เฉพาะเมื่อ Un สั่งให้รายงาน คือ `/close-window`
- commit เฉพาะไฟล์ของตัวเอง: `git add -- <paths> && git commit -m "<ข้อความ>" -- <paths>` ห้าม `git add -A` · ข้อความ commit ลงท้ายด้วยบรรทัดลายเซ็นของบ้าน (Rule 8)

## จบงาน

1. **ready to ship**: เขียนรายงานตาม `~/.claude/skills/night-shift/templates/ready.md` เป็นไฟล์ outbox เช่น
   `ψ/outbox/<YYYY-MM-DD_HH-MM>_<เลขใบ>-to-<เลข PM>-pm_ready.md` commit แล้วจบ turn ด้วย `READY <ใบ> · <path> · รอ Un` แล้วรอ
   (ไม่ hey ไม่ rrr ไม่ปิดหน้าต่าง)
2. **งานจบจริง**: รอ Un สั่งให้รายงาน (`/close-window` ที่ Un พิมพ์ หรือ PM ส่งให้ตามคำ Un) ไม่เริ่มรายงานเอง

## Jira

- In Progress ตอนเริ่ม · Traceability ตอนเริ่มและจุดสำคัญ ผ่าน Haiku พร้อม AI attribution ตามเครื่องมือของ project · ผู้รับไม่เปลี่ยน
