R K LITTLE BUDS SCHOOL - MONGODB APPLICATION CONVERSION
======================================================

WHAT CHANGED
------------
- Flask SQL data is now read from and written to MongoDB database `school_records`.
- The existing school tables keep their names and columns in MongoDB collections:
  records, fields, settings, parents, att_daily, staff_users, audit,
  class_teachers, class_teacher_assign, notice_reads, exam_names.
- A short-lived in-memory SQLite engine is used only to preserve the existing
  application's SQL query behavior. It is not a persistent database and no
  school records are saved to Render's local filesystem.
- Commits synchronize changed rows to MongoDB. The original SQLite data is not
  deleted or overwritten by this conversion.
- New photos and videos uploaded through the Flask app are stored in MongoDB
  GridFS. The media route serves them back to the website. Existing old local
  upload paths continue to be read from `static/uploads` if those files exist.
- SQLite backup downloads are generated from the current MongoDB data.

RENDER ENVIRONMENT VARIABLES
----------------------------
MONGODB_URI       = your MongoDB Atlas connection string (keep it secret)
MONGODB_DATABASE  = school_records
SECRET_KEY        = a long random secret value (recommended)

Do not put the MongoDB URI or password in GitHub, source files, screenshots,
or chat messages. Add it only in Render's Environment settings.

DEPENDENCIES
------------
requirements.txt includes pymongo[srv] for Atlas and GridFS.

IMPORTANT TESTING STATUS
------------------------
- Python syntax compilation passed for app.py and mongo_sqlite_bridge.py.
- A local isolated fake-Mongo test passed for insert, update, and delete
  synchronization through the compatibility bridge.
- This package has NOT yet been run against the user's live Atlas database or
  tested through all Flask pages. Do not deploy it to the live Render service
  until the staged test checklist has been completed.
- Existing images that were saved only on a previous Render instance cannot be
  recovered by this conversion. New uploads are stored persistently in GridFS.

SAFE DEPLOYMENT
---------------
1. Keep the current Render deployment unchanged as rollback.
2. Test this package locally with the MONGODB_URI supplied through a hidden
   environment-variable prompt; never paste credentials into chat.
3. Check the public website, admin login, student CRUD, staff/parent portals,
   attendance, marks, notices, reports, class promotion, backups, and photo/video
   uploads before deploying.
4. Deploy only after those checks pass. Keep the original school.db and backup
   files untouched until the new app has been verified in production.

ATLAS SMOKE TEST
----------------
After extracting the ZIP and installing dependencies, run:
  python test_mongodb_conversion.py

Set MONGODB_URI in PowerShell first (use a hidden prompt; do not put the URI
inside a Python file). The smoke test creates and removes a temporary settings
row and a temporary GridFS file. It does not alter the school's real records.
