"""Generate the sample CSV files of the three datasets.

Standard library only. The seed is fixed, so every run writes the same files (checked with
CPython 3.14; tests/test_dataset_files.py compares the result with the committed files).

    python datasets/generate.py           write datasets/<id>/<table>.csv
    python datasets/generate.py --check   exit 1 if a file on disk differs
"""

import csv
import io
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SEED = 20261014

FIRST_NAMES = ["Anan", "Benja", "Chai", "Dao", "Ekk", "Fah", "Gan", "Hathai", "Itt", "Jira",
               "Kanya", "Lek", "Mali", "Nop", "Orn", "Pim", "Rung", "Somchai", "Tida", "Wit"]
LAST_NAMES = ["Sukjai", "Kittisak", "Prasert", "Srisawat", "Thongdee", "Wongsa", "Chaiyo", "Boonmee",
              "Intara", "Jantra", "Ruangrit", "Saetang", "Phromma", "Namwong", "Meesuk"]


def people(rng, count):
    """Return ``count`` different full names."""
    names = [f"{first} {last}" for first in FIRST_NAMES for last in LAST_NAMES]
    rng.shuffle(names)
    return names[:count]


def to_csv(header, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow(["" if value is None else value for value in row])
    return buffer.getvalue()


def money(value):
    return f"{value:.2f}"


def school():
    rng = random.Random(SEED + 1)
    majors = ["Computer Science", "Business Analytics", "Mathematics", "Information Systems"]
    prefix = {"Computer Science": "CS", "Business Analytics": "BA", "Mathematics": "MA", "Information Systems": "IS"}
    titles = {
        "Computer Science": ["Programming Fundamentals", "Data Structures", "Database Systems",
                             "Operating Systems", "Computer Networks"],
        "Business Analytics": ["Business Statistics", "Data Visualization", "Marketing Analytics",
                               "Decision Models", "Forecasting"],
        "Mathematics": ["Calculus I", "Linear Algebra", "Probability", "Discrete Mathematics", "Numerical Methods"],
        "Information Systems": ["Systems Analysis", "IT Project Management", "Information Security",
                                "Enterprise Systems", "Cloud Computing"],
    }
    no_instructor = {"MA501", "IS501"}  # courses nobody teaches yet
    no_students = {"CS501", "BA501"}    # courses nobody has taken
    names = people(rng, 62)

    instructors = [[i + 1, names[i], majors[i % 4], date(2010 + i, 6, 1).isoformat()] for i in range(12)]
    teachers = {major: [row[0] for row in instructors if row[2] == major] for major in majors}

    courses, weights = [], {}
    for major in majors:
        for n, title in enumerate(titles[major]):
            code = f"{prefix[major]}{(n + 1) * 100 + 1}"
            teacher = None if code in no_instructor else teachers[major][n % 3]
            courses.append([code, title, [3, 3, 4, 3, 2][n], major, teacher])
            weights[code] = [6, 5, 3, 2, 2][n]  # first-year courses are the popular ones

    students = []
    for i in range(50):
        major = majors[i % 4]
        students.append([i + 1, names[12 + i], major, 1 + (i // 4) % 4, money(rng.uniform(2.0, 4.0)),
                         rng.choice(teachers[major])])

    open_courses = [course[0] for course in courses if course[0] not in no_students]
    open_weights = [weights[code] for code in open_courses]
    semesters = ["2025-1", "2025-2", "2026-1", "2026-2"]
    grades = ["A", "B+", "B", "C+", "C", "D+", "D", "F"]
    enrollments = []
    for student_id in range(1, 48):  # students 48 to 50 never enrolled
        wanted = 6 if student_id <= 5 else 5
        picked = []
        while len(picked) < wanted:
            code = rng.choices(open_courses, open_weights)[0]
            if code not in picked:
                picked.append(code)
        for code in picked:
            semester = rng.choice(semesters)
            grade = None if semester == "2026-2" else rng.choices(grades, [4, 5, 6, 5, 4, 2, 1, 1])[0]
            enrollments.append([len(enrollments) + 1, student_id, code, semester, grade])

    return {
        "school/instructors.csv": to_csv(["instructor_id", "name", "department", "hire_date"], instructors),
        "school/courses.csv": to_csv(["course_code", "title", "credits", "department", "instructor_id"], courses),
        "school/students.csv": to_csv(["student_id", "name", "major", "year", "gpa", "advisor_id"], students),
        "school/enrollments.csv": to_csv(["enrollment_id", "student_id", "course_code", "semester", "grade"],
                                         enrollments),
    }


def shop():
    rng = random.Random(SEED + 2)
    cities = ["Bangkok", "Chiang Mai", "Khon Kaen", "Phuket", "Hat Yai", "Nakhon Ratchasima"]
    names = people(rng, 60)
    customers = [[i + 1, names[i], cities[i % 6], (date(2023, 7, 1) + timedelta(days=9 * i)).isoformat()]
                 for i in range(60)]

    lines = {
        "Stationery": ["Notebook", "Pen Set", "Sticky Notes", "Desk Organizer", "Marker Pack", "Planner",
                       "Stapler", "Paper Ream"],
        "Home": ["Desk Lamp", "Floor Mat", "Storage Box", "Wall Clock", "Cushion", "Laundry Basket",
                 "Photo Frame", "Curtain Set"],
        "Electronics": ["USB Cable", "Wireless Mouse", "Keyboard", "Power Bank", "Webcam", "Bluetooth Speaker",
                        "Earbuds", "Phone Stand"],
        "Kitchen": ["Water Bottle", "Lunch Box", "Frying Pan", "Knife Set", "Cutting Board", "Coffee Mug",
                    "Rice Cooker", "Kettle"],
        "Sports": ["Yoga Mat", "Jump Rope", "Dumbbell Pair", "Football", "Badminton Racket", "Running Belt",
                   "Swim Goggles", "Gym Towel"],
    }
    products = []
    for category, items in lines.items():
        for item in items:
            price = rng.randrange(39, 2990) + rng.choice([0, 0.5])
            products.append([len(products) + 1, item, category, money(price),
                             "true" if rng.random() < 0.9 else "false"])

    # Customers 56 to 60 never order; each of the other 55 orders at least once.
    owners = list(range(1, 56)) + [rng.randrange(1, 56) for _ in range(245)]
    rng.shuffle(owners)
    statuses = ["completed"] * 270 + ["cancelled"] * 18 + ["pending"] * 12
    rng.shuffle(statuses)
    orders = []
    for i in range(300):
        day = date(2025, 1, 2) + timedelta(days=2 * i + rng.randrange(2))
        orders.append([i + 1, owners[i], day.isoformat(), statuses[i]])

    counts = [1] * 300  # items per order: 800 in all, at most 6 in one order
    for _ in range(500):
        while True:
            i = rng.randrange(300)
            if counts[i] < 6:
                counts[i] += 1
                break
    # Products 38 to 40 are never sold; each of the other 37 is sold at least once.
    must_sell = list(range(1, 38))
    rng.shuffle(must_sell)
    items, totals = [], {}
    for order_id, count in enumerate(counts, start=1):
        chosen = []
        while len(chosen) < count:
            product_id = must_sell.pop() if must_sell else rng.randrange(1, 38)
            if product_id not in chosen:
                chosen.append(product_id)
        for product_id in chosen:
            qty = rng.randrange(1, 6)
            price = products[product_id - 1][3]
            items.append([len(items) + 1, order_id, product_id, qty, price])
            totals[order_id] = totals.get(order_id, 0) + qty * float(price)

    methods = ["card", "bank_transfer", "cash_on_delivery", "wallet"]
    cancelled = [order[0] for order in orders if order[3] == "cancelled"]
    paid = {order[0] for order in orders if order[3] == "completed"} | set(rng.sample(cancelled, 10))
    payments = []
    for order_id, _, day, _ in orders:
        if order_id in paid:
            moment = datetime.fromisoformat(day) + timedelta(
                days=rng.randrange(6), hours=rng.randrange(8, 24), minutes=rng.randrange(60), seconds=rng.randrange(60))
            payments.append([len(payments) + 1, order_id, rng.choice(methods), money(totals[order_id]),
                             moment.strftime("%Y-%m-%d %H:%M:%S")])

    return {
        "shop/customers.csv": to_csv(["customer_id", "name", "city", "signup_date"], customers),
        "shop/products.csv": to_csv(["product_id", "product_name", "category", "price", "in_stock"], products),
        "shop/orders.csv": to_csv(["order_id", "customer_id", "order_date", "status"], orders),
        "shop/order_items.csv": to_csv(["order_item_id", "order_id", "product_id", "qty", "unit_price"], items),
        "shop/payments.csv": to_csv(["payment_id", "order_id", "method", "amount", "paid_at"], payments),
    }


def company():
    rng = random.Random(SEED + 3)
    departments = [[1, "Executive Office", "Bangkok"], [2, "Engineering", "Bangkok"], [3, "Product", "Bangkok"],
                   [4, "Sales", "Chiang Mai"], [5, "Marketing", "Bangkok"], [6, "Finance", "Bangkok"],
                   [7, "Human Resources", "Khon Kaen"], [8, "Customer Support", "Chiang Mai"]]
    names = people(rng, 120)
    employees = []

    def hire(department_id, manager_id, title, low, high):
        employee_id = len(employees) + 1
        start = date(2015, 1, 1) + timedelta(days=rng.randrange(3600))
        salary = rng.randrange(low, high + 1, 500)
        employees.append([employee_id, names[employee_id - 1], department_id, manager_id, title,
                          start.isoformat(), None, money(salary)])
        return employee_id

    # Five levels: 1 chief, 7 directors, 21 managers, 56 specialists, 35 associates = 120.
    chief = hire(1, None, "Chief Executive Officer", 250000, 250000)
    directors = {d: hire(d, chief, "Director", 140000, 180000) for d in range(2, 9)}
    managers = {d: [hire(d, directors[d], "Manager", 80000, 110000) for _ in range(3)] for d in range(2, 9)}
    specialists = {d: [hire(d, rng.choice(managers[d]), "Specialist", 40000, 65000) for _ in range(8)]
                   for d in range(2, 9)}
    for d in range(2, 9):
        for _ in range(5):
            hire(d, rng.choice(specialists[d]), "Associate", 22000, 35000)
    for employee_id in rng.sample(range(30, 121), 10):  # ten people left during 2026
        employees[employee_id - 1][6] = (date(2026, 1, 15) + timedelta(days=rng.randrange(240))).isoformat()

    payroll = []
    for employee in employees:
        base = float(employee[7])
        for month in range(1, 13):
            if month == 12:
                bonus = round(base * rng.uniform(0.5, 1.5), -2)
            elif month == 6 and rng.random() < 0.3:
                bonus = round(base * 0.1, -2)
            else:
                bonus = 0
            payroll.append([len(payroll) + 1, employee[0], date(2025, month, 1).isoformat(), money(base), money(bonus)])

    project_names = ["Atlas", "Beacon", "Comet", "Delta", "Echo", "Falcon", "Garnet", "Harbor", "Ion", "Jade",
                     "Kite", "Lotus", "Meteor", "Nimbus", "Orbit"]
    projects = []
    for i, name in enumerate(project_names):
        start = date(2024, 3, 1) + timedelta(days=60 * i)
        end = None if i >= 11 else (start + timedelta(days=rng.randrange(120, 400))).isoformat()  # last 4 still open
        projects.append([i + 1, f"Project {name}", 2 + i % 7, start.isoformat(), end,
                         money(rng.randrange(200, 5001) * 1000)])

    busy = rng.sample(range(9, 121), 20)  # twenty people on five projects each
    pairs = [(employee_id, project_id) for employee_id in busy for project_id in rng.sample(range(1, 16), 5)]
    others = [(employee_id, project_id) for employee_id in range(9, 121) if employee_id not in busy
              for project_id in range(1, 16)]
    pairs += rng.sample(others, 200)
    pairs.sort()
    roles = ["lead", "developer", "analyst", "tester", "designer"]
    assignments = [[employee_id, project_id, rng.choice(roles), rng.randrange(2, 13)]
                   for employee_id, project_id in pairs]

    return {
        "company/departments.csv": to_csv(["department_id", "name", "location"], departments),
        "company/employees.csv": to_csv(["employee_id", "name", "department_id", "manager_id", "job_title",
                                         "hire_date", "resigned_date", "base_salary"], employees),
        "company/payroll.csv": to_csv(["payroll_id", "employee_id", "pay_month", "gross_pay", "bonus"], payroll),
        "company/projects.csv": to_csv(["project_id", "name", "department_id", "start_date", "end_date", "budget"],
                                       projects),
        "company/project_assignments.csv": to_csv(["employee_id", "project_id", "assigned_role", "hours_per_week"],
                                                  assignments),
    }


def build():
    """Return {"<dataset>/<table>.csv": text} for all fourteen tables; lines end with \\n."""
    files = {}
    for part in (school(), shop(), company()):
        files.update(part)
    return files


def main(argv):
    check = "--check" in argv
    files = build()
    stale = []
    for name, text in files.items():
        path = ROOT / name
        if check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(name)
            continue
        path.parent.mkdir(exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
    if stale:
        print("differs: " + ", ".join(stale))
        return 1
    print(f"{'checked' if check else 'wrote'} {len(files)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
