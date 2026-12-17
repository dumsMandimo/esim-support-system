"""eSIM Customer Activation & Support Management System (demo).
Run:  python app.py   ->  http://127.0.0.1:5000
"""
import os, random, sqlite3, string
from datetime import datetime, timedelta
from flask import Flask, g, render_template, request, redirect, url_for, flash, abort

app = Flask(__name__)
app.secret_key = "dev-only-secret"
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "esim.db")
FAIL_RATE = 0.15  # chance a simulated activation fails

# Status lifecycle: which moves are legal from each state
ALLOWED = {
    "Unassigned": ["Pending"],
    "Pending": ["Active", "Failed", "Unassigned"],
    "Failed": ["Pending", "Unassigned"],
    "Active": ["Suspended"],
    "Suspended": ["Active", "Unassigned"],
}
FAILURE_REASONS = {
    "Device not eSIM compatible": "Check the phone model against the eSIM-compatible list and confirm it is carrier-unlocked.",
    "Activation code expired": "Generate a new activation code and send the employee a fresh QR code.",
    "Network timeout": "Ask the employee to connect to stable Wi-Fi, then retry the activation.",
    "Profile download failed": "Remove the partial eSIM profile in device settings, then retry.",
    "EID mismatch": "The code is bound to a different device. Re-issue it for the employee's correct EID.",
}
SYMPTOMS = {
    "No data connection": ["Confirm the eSIM line is turned on in device settings.", "Turn on Mobile Data and check the correct line is selected for data.", "Check the APN matches the plan's APN settings.", "Toggle airplane mode, then restart the device.", "If still failing, open a ticket and escalate to network operations."],
    "No signal / no service": ["Check the eSIM status in this system is Active, not Suspended.", "Turn on Data Roaming if the employee is abroad.", "Select the network manually in settings and try another operator.", "Restart the device and re-check coverage in the area."],
    "Slow data speeds": ["Check the plan's data allowance has not been used up or throttled.", "Compare speed tests on Wi-Fi and mobile data.", "Ask the employee to move to a better coverage area.", "Reset network settings, then retest."],
    "Cannot install eSIM profile": ["Confirm the device is eSIM-compatible and unlocked.", "Make sure the device has an internet connection while installing.", "Check the activation code has not expired or been used already.", "Re-issue the activation code and retry."],
    "Calls or SMS not working": ["Check the correct line is selected for calls and messages.", "Turn on VoLTE / Wi-Fi calling if the plan supports it.", "Check the Do Not Disturb and call-barring settings.", "Open a ticket if the problem persists."],
}
COLORS = {"Active": "success", "Pending": "warning", "Failed": "danger", "Unassigned": "secondary", "Suspended": "dark",
          "Open": "danger", "In Progress": "warning", "Resolved": "success", "Closed": "secondary",
          "High": "danger", "Medium": "warning", "Low": "secondary"}
CATEGORIES = ["Activation", "Connectivity", "Billing", "Device", "Other"]
TICKET_STATUSES = ["Open", "In Progress", "Resolved", "Closed"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, name TEXT, contact_email TEXT, plan TEXT);
CREATE TABLE IF NOT EXISTS employees(id INTEGER PRIMARY KEY, customer_id INT, name TEXT, email TEXT, department TEXT);
CREATE TABLE IF NOT EXISTS esims(id INTEGER PRIMARY KEY, customer_id INT, iccid TEXT UNIQUE, activation_code TEXT,
  status TEXT DEFAULT 'Unassigned', employee_id INT, plan TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS activation_attempts(id INTEGER PRIMARY KEY, esim_id INT, success INT, failure_reason TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY, customer_id INT, esim_id INT, category TEXT, priority TEXT,
  subject TEXT, description TEXT, status TEXT DEFAULT 'Open', resolution TEXT, created_at TEXT, resolved_at TEXT);
"""

def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d:
        d.close()

@app.template_filter("color")
def color(s):
    return COLORS.get(s, "secondary")

# ---------- business logic ----------
def get_esim(esim_id):
    return db().execute("SELECT * FROM esims WHERE id=?", (esim_id,)).fetchone()

def transition(esim_id, new, **extra):
    """Move an eSIM to a new status, enforcing the lifecycle rules."""
    e = get_esim(esim_id)
    if e is None:
        abort(404)
    if new not in ALLOWED[e["status"]]:
        raise ValueError(f"An eSIM that is {e['status']} cannot become {new}.")
    fields = {"status": new, "updated_at": now(), **extra}
    db().execute(f"UPDATE esims SET {', '.join(k + '=?' for k in fields)} WHERE id=?", [*fields.values(), esim_id])

def activate(esim_id):
    """Simulate an activation attempt and log it. Returns (success, reason)."""
    e = get_esim(esim_id)
    if e is None:
        abort(404)
    if e["status"] == "Failed":
        transition(esim_id, "Pending")  # retry
    elif e["status"] != "Pending":
        raise ValueError("Only Pending or Failed eSIMs can be activated. Assign the eSIM to an employee first.")
    ok = random.random() >= FAIL_RATE
    reason = None if ok else random.choice(list(FAILURE_REASONS))
    db().execute("INSERT INTO activation_attempts(esim_id,success,failure_reason,created_at) VALUES(?,?,?,?)",
                 (esim_id, int(ok), reason, now()))
    transition(esim_id, "Active" if ok else "Failed")
    return ok, reason

# ---------- seed data ----------
def init_db():
    d = db()
    d.executescript(SCHEMA)
    if d.execute("SELECT COUNT(*) FROM customers").fetchone()[0]:
        return
    d.execute("INSERT INTO customers(name,contact_email,plan) VALUES('Acme Logistics','it@acme.example','Business 10GB')")
    first = ["Thabo", "Aisha", "Liam", "Naledi", "Chen", "Sofia", "Jabu", "Priya", "Ethan", "Zanele", "Omar", "Mia"]
    last = ["Nkosi", "Patel", "Smith", "Dlamini", "Wang", "Naidoo", "Jacobs", "Khumalo", "Botha", "Mokoena"]
    depts = ["Sales", "Operations", "Finance", "Engineering", "Support", "HR"]
    for i in range(100):
        n = f"{random.choice(first)} {random.choice(last)}"
        d.execute("INSERT INTO employees(customer_id,name,email,department) VALUES(1,?,?,?)",
                  (n, f"{n.lower().replace(' ', '.')}{i}@acme.example", random.choice(depts)))
        iccid = "8927" + "".join(random.choices(string.digits, k=15))
        code = "LPA:1$smdp.example.com$" + "".join(random.choices(string.ascii_uppercase + string.digits, k=16))
        d.execute("INSERT INTO esims(customer_id,iccid,activation_code,plan,updated_at) VALUES(1,?,?,'Business 10GB',?)",
                  (iccid, code, now()))
    for i in range(1, 81):            # 80 assigned, 20 left unassigned
        transition(i, "Pending", employee_id=i)
        if random.random() < 0.7:     # rest stay Pending
            activate(i)
    for r in d.execute("SELECT id FROM esims WHERE status='Active' LIMIT 3").fetchall():
        transition(r["id"], "Suspended")
    t = datetime.now()
    seeds = [(5, "Connectivity", "High", "No mobile data after install", "Open", None, 2),
             (12, "Activation", "Medium", "QR code will not scan", "In Progress", None, 5),
             (20, "Device", "Low", "Is my phone eSIM compatible?", "Resolved", "Confirmed the model supports eSIM; activation succeeded.", 30),
             (31, "Connectivity", "Medium", "Slow speeds in the office", "Closed", "Reset network settings; speeds back to normal.", 50)]
    for esim, cat, pri, subj, st, res, hrs_ago in seeds:
        created = (t - timedelta(hours=hrs_ago)).strftime("%Y-%m-%d %H:%M:%S")
        resolved = (t - timedelta(hours=hrs_ago - 4)).strftime("%Y-%m-%d %H:%M:%S") if res else None
        d.execute("INSERT INTO tickets(customer_id,esim_id,category,priority,subject,description,status,resolution,created_at,resolved_at) VALUES(1,?,?,?,?,?,?,?,?,?)",
                  (esim, cat, pri, subj, "", st, res, created, resolved))
    d.commit()

with app.app_context():
    init_db()

# ---------- routes ----------
@app.route("/")
def dashboard():
    d = db()
    counts = {s: 0 for s in ALLOWED}
    for r in d.execute("SELECT status, COUNT(*) c FROM esims GROUP BY status"):
        counts[r["status"]] = r["c"]
    att = d.execute("SELECT COUNT(*) t, COALESCE(SUM(success),0) s FROM activation_attempts").fetchone()
    rate = round(100 * att["s"] / att["t"]) if att["t"] else 0
    failed = d.execute("""SELECT e.id, e.iccid, emp.name emp, e.updated_at,
        (SELECT failure_reason FROM activation_attempts a WHERE a.esim_id=e.id ORDER BY a.id DESC LIMIT 1) reason
        FROM esims e LEFT JOIN employees emp ON emp.id=e.employee_id WHERE e.status='Failed' ORDER BY e.updated_at DESC""").fetchall()
    reasons = d.execute("SELECT failure_reason r, COUNT(*) c FROM activation_attempts WHERE success=0 GROUP BY r ORDER BY c DESC").fetchall()
    tix = {s: 0 for s in TICKET_STATUSES}
    for r in d.execute("SELECT status, COUNT(*) c FROM tickets GROUP BY status"):
        tix[r["status"]] = r["c"]
    avg = d.execute("SELECT AVG((julianday(resolved_at)-julianday(created_at))*24) FROM tickets WHERE resolved_at IS NOT NULL").fetchone()[0]
    return render_template("dashboard.html", counts=counts, att=att, rate=rate, failed=failed,
                           reasons=reasons, tix=tix, avg=round(avg, 1) if avg else None)

@app.route("/esims")
def esims():
    status, q = request.args.get("status", ""), request.args.get("q", "").strip()
    sql = "SELECT e.*, emp.name emp FROM esims e LEFT JOIN employees emp ON emp.id=e.employee_id WHERE 1=1"
    args = []
    if status:
        sql += " AND e.status=?"; args.append(status)
    if q:
        sql += " AND (e.iccid LIKE ? OR emp.name LIKE ?)"; args += [f"%{q}%"] * 2
    rows = db().execute(sql + " ORDER BY e.id", args).fetchall()
    return render_template("esims.html", rows=rows, status=status, q=q, statuses=list(ALLOWED))

@app.route("/esims/<int:esim_id>")
def esim_detail(esim_id):
    d = db()
    e = d.execute("""SELECT e.*, emp.name emp, emp.email emp_email, emp.department FROM esims e
        LEFT JOIN employees emp ON emp.id=e.employee_id WHERE e.id=?""", (esim_id,)).fetchone()
    if e is None:
        abort(404)
    attempts = d.execute("SELECT * FROM activation_attempts WHERE esim_id=? ORDER BY id DESC", (esim_id,)).fetchall()
    free = d.execute("SELECT * FROM employees WHERE id NOT IN (SELECT employee_id FROM esims WHERE employee_id IS NOT NULL) ORDER BY name").fetchall()
    tickets = d.execute("SELECT * FROM tickets WHERE esim_id=? ORDER BY id DESC", (esim_id,)).fetchall()
    tip = None
    if e["status"] == "Failed" and attempts:
        tip = (attempts[0]["failure_reason"], FAILURE_REASONS.get(attempts[0]["failure_reason"]))
    return render_template("esim.html", e=e, attempts=attempts, free=free, tickets=tickets, tip=tip)

@app.post("/esims/<int:esim_id>/<action>")
def esim_action(esim_id, action):
    try:
        if action == "assign":
            transition(esim_id, "Pending", employee_id=int(request.form["employee_id"]))
            flash("eSIM assigned. It is now Pending activation.", "success")
        elif action in ("activate", "retry"):
            ok, reason = activate(esim_id)
            flash("Activation succeeded." if ok else f"Activation failed: {reason}.", "success" if ok else "danger")
        elif action == "suspend":
            transition(esim_id, "Suspended"); flash("eSIM suspended.", "warning")
        elif action == "reactivate":
            transition(esim_id, "Active"); flash("eSIM reactivated.", "success")
        elif action == "release":
            transition(esim_id, "Unassigned", employee_id=None); flash("eSIM released back to stock.", "info")
        else:
            abort(404)
        db().commit()
    except (ValueError, KeyError) as ex:
        db().rollback(); flash(str(ex), "danger")
    return redirect(request.referrer or url_for("esim_detail", esim_id=esim_id))

@app.post("/activate-pending")
def activate_pending():
    ids = [r["id"] for r in db().execute("SELECT id FROM esims WHERE status='Pending'")]
    ok = sum(activate(i)[0] for i in ids)
    db().commit()
    flash(f"Processed {len(ids)} pending eSIMs: {ok} activated, {len(ids) - ok} failed.", "info")
    return redirect(url_for("esims"))

@app.route("/tickets", methods=["GET", "POST"])
def tickets():
    d = db()
    if request.method == "POST":
        f = request.form
        d.execute("INSERT INTO tickets(customer_id,esim_id,category,priority,subject,description,created_at) VALUES(1,?,?,?,?,?,?)",
                  (f.get("esim_id") or None, f["category"], f["priority"], f["subject"], f.get("description", ""), now()))
        d.commit(); flash("Ticket created.", "success")
        return redirect(url_for("tickets"))
    status = request.args.get("status", "")
    sql = "SELECT t.*, e.iccid FROM tickets t LEFT JOIN esims e ON e.id=t.esim_id"
    rows = d.execute(sql + (" WHERE t.status=?" if status else "") + " ORDER BY t.id DESC", (status,) if status else ()).fetchall()
    options = d.execute("SELECT e.id, e.iccid, emp.name emp FROM esims e LEFT JOIN employees emp ON emp.id=e.employee_id ORDER BY e.id").fetchall()
    return render_template("tickets.html", rows=rows, options=options, status=status, statuses=TICKET_STATUSES,
                           categories=CATEGORIES, preselect=request.args.get("esim_id", type=int))

@app.post("/tickets/<int:tid>/update")
def ticket_update(tid):
    st, res = request.form["status"], request.form.get("resolution", "").strip()
    if st in ("Resolved", "Closed") and not res:
        flash("Add resolution notes before resolving or closing a ticket.", "danger")
    else:
        db().execute("""UPDATE tickets SET status=?, resolution=?,
            resolved_at = CASE WHEN ? IN ('Resolved','Closed') THEN COALESCE(resolved_at, ?) ELSE NULL END WHERE id=?""",
                     (st, res or None, st, now(), tid))
        db().commit(); flash(f"Ticket #{tid} updated.", "success")
    return redirect(url_for("tickets"))

@app.route("/troubleshoot")
def troubleshoot():
    s = request.args.get("symptom", "")
    return render_template("troubleshoot.html", symptoms=SYMPTOMS, symptom=s, steps=SYMPTOMS.get(s), reasons=FAILURE_REASONS)

if __name__ == "__main__":
    app.run(debug=True)
