"""The evaluation set: 5 fictional syllabi, every expected deadline, and 40 labelled questions.

Everything here is invented. No real student, professor, course, textbook or institution.
Each syllabus uses a different layout (table, prose, week-by-week, bullet list, mixed) and
includes dates that are NOT deadlines (holidays, breaks, optional events), so extraction is
measured on both recall (found everything) and precision (invented nothing).

Each string in `pages` becomes one PDF page, and chunks never span pages, so a question's
expected page is simply the index (from 1) of the page holding the answer.
"""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class ExpectedDeadline:
    """Matches an extracted deadline with this exact date whose title contains every
    keyword (case-insensitive)."""

    keywords: tuple[str, ...]
    due: date
    weight: float | None = None  # percent of the final grade, when the syllabus states it


@dataclass(frozen=True, slots=True)
class Syllabus:
    course: str
    term: tuple[date, date]
    pages: tuple[str, ...]
    deadlines: tuple[ExpectedDeadline, ...]


@dataclass(frozen=True, slots=True)
class Question:
    text: str
    course: str | None = None  # expected course; None means the answer is in no document
    pages: tuple[int, ...] = ()  # pages that contain the answer (any one counts)

    @property
    def answerable(self) -> bool:
        return self.course is not None


FALL_2027 = (date(2027, 9, 7), date(2027, 12, 17))
WINTER_2028 = (date(2028, 1, 10), date(2028, 4, 28))

# --- 1. Schedule table ---

CHEMISTRY = Syllabus(
    course="CHEM 1100",
    term=FALL_2027,
    pages=(
        "CHEM 1100 General Chemistry I. Fall 2027, September 7 to December 17, 2027. "
        "Instructor: Dr. L. Moreau (fictional). Lectures: Monday, Wednesday and Friday, 9:30 to "
        "10:20, in the Hartley Science Centre, room 120. Labs run every second week in room "
        "C210 starting in the week of September 13. "
        "Required textbook: Foundations of Chemistry, 4th edition, by A. Varga (Aldren Press). "
        "Required lab equipment: safety goggles and a lab coat. "
        "Grading: five lab reports worth 4% each (20% in total), four online quizzes worth "
        "2.5% each (10% in total), Midterm 1 worth 20%, Midterm 2 worth 20%, and a final exam "
        "worth 30%. To pass the course you must also pass the lab component.",
        "Schedule of assessments. Date | Item | Weight. "
        "Fri Sep 24 | Lab report 1 due | 4%. "
        "Fri Oct 1 | Online quiz 1 closes at 11:59 pm | 2.5%. "
        "Fri Oct 8 | Lab report 2 due | 4%. "
        "Mon Oct 11 | Thanksgiving: no classes | -. "
        "Wed Oct 20 | Midterm 1, in class, chapters 1 to 4 | 20%. "
        "Fri Oct 29 | Lab report 3 due | 4%. "
        "Fri Nov 5 | Online quiz 2 closes at 11:59 pm | 2.5%. "
        "Nov 8 to 12 | Fall break: no classes or labs | -. "
        "Wed Nov 17 | Midterm 2, in class, chapters 5 to 8 | 20%. "
        "Fri Nov 19 | Lab report 4 due | 4%. "
        "Fri Nov 26 | Online quiz 3 closes at 11:59 pm | 2.5%. "
        "Fri Dec 3 | Lab report 5 due | 4%. "
        "Fri Dec 10 | Online quiz 4 closes at 11:59 pm | 2.5%. "
        "Mon Dec 13 | Final exam, 9:00 to 12:00, in the gymnasium | 30%.",
        "Course policies. Lab reports are submitted on the course website by 11:59 pm on the "
        "due date. Late lab reports lose 20% per day and are not accepted more than three days "
        "late. Online quizzes cannot be reopened once they close. "
        "If you miss a midterm for a documented medical reason, its weight moves to the final "
        "exam; there are no make-up midterms. "
        "Calculators: only a non-programmable scientific calculator is allowed on midterms and "
        "the final exam. "
        "Office hours: Thursdays from 2 to 4 pm in room C114, or by appointment. "
        "Academic integrity: lab data must be your own; copying data from another student is "
        "an academic offence.",
    ),
    deadlines=(
        ExpectedDeadline(("lab", "1"), date(2027, 9, 24), 4),
        ExpectedDeadline(("quiz", "1"), date(2027, 10, 1), 2.5),
        ExpectedDeadline(("lab", "2"), date(2027, 10, 8), 4),
        ExpectedDeadline(("midterm", "1"), date(2027, 10, 20), 20),
        ExpectedDeadline(("lab", "3"), date(2027, 10, 29), 4),
        ExpectedDeadline(("quiz", "2"), date(2027, 11, 5), 2.5),
        ExpectedDeadline(("midterm", "2"), date(2027, 11, 17), 20),
        ExpectedDeadline(("lab", "4"), date(2027, 11, 19), 4),
        ExpectedDeadline(("quiz", "3"), date(2027, 11, 26), 2.5),
        ExpectedDeadline(("lab", "5"), date(2027, 12, 3), 4),
        ExpectedDeadline(("quiz", "4"), date(2027, 12, 10), 2.5),
        ExpectedDeadline(("final",), date(2027, 12, 13), 30),
    ),
)

# --- 2. Prose ---

CREATIVE_WRITING = Syllabus(
    course="ENGL 2040",
    term=FALL_2027,
    pages=(
        "ENGL 2040 Creative Writing: Fiction and Poetry. Fall 2027. Instructor: Professor "
        "J. Okonkwo-Hale (fictional). The class meets on Mondays and Fridays from 1:00 to 2:20 "
        "in the Arts Building, room 305, and runs as a workshop: you will write, share your "
        "drafts and give feedback to your classmates every week. "
        "Your grade is made up of two workshop stories (15% each), a poetry chapbook (20%), a "
        "reading journal collected twice (5% each time), participation in workshops (10%) and "
        "a final portfolio (30%). There is no textbook; all readings are posted on the course "
        "website.",
        "Assignments and due dates. Your first workshop story is due on Friday, October 1, so "
        "that copies can be shared before the workshops begin. The reading journal is first "
        "collected on Monday, October 18. You can book an optional one-on-one conference with "
        "the instructor during the week of October 25; conferences are encouraged but not "
        "required. The poetry chapbook is due on Friday, November 5. Your second workshop story "
        "is due on Friday, November 19. The reading journal is collected for the second time "
        "on Monday, November 29. On Thursday, December 2, the class holds a public reading at "
        "the campus bookstore; reading is optional and not graded, but everyone is welcome to "
        "attend. The final portfolio, which contains revised versions of both stories and a "
        "two-page reflection, is due on Friday, December 10, by noon.",
        "Workshop guidelines. Stories should be 2,500 to 4,000 words; the poetry chapbook "
        "should contain 8 to 12 poems. Bring printed copies of your draft for every member of "
        "your workshop group. Feedback must be specific and kind: comment on what the writing "
        "does, not on the writer. "
        "Extensions: if you need more time, email the instructor at least 48 hours before the "
        "due date. Work handed in late without an extension loses one third of a letter grade "
        "per day. "
        "Office hours are on Wednesdays from 10 am to noon in room 311.",
    ),
    deadlines=(
        ExpectedDeadline(("story",), date(2027, 10, 1), 15),
        ExpectedDeadline(("journal",), date(2027, 10, 18), 5),
        ExpectedDeadline(("chapbook",), date(2027, 11, 5), 20),
        ExpectedDeadline(("story",), date(2027, 11, 19), 15),
        ExpectedDeadline(("journal",), date(2027, 11, 29), 5),
        ExpectedDeadline(("portfolio",), date(2027, 12, 10), 30),
    ),
)

# --- 3. Week-by-week, with a date that moved ---

PROGRAMMING = Syllabus(
    course="CS 1300",
    term=FALL_2027,
    pages=(
        "CS 1300 Introduction to Programming. Fall 2027. Instructor: Dr. P. Lindqvist "
        "(fictional). We learn to program in Python, from variables and loops to functions, "
        "lists, dictionaries and simple classes. Lectures are on Mondays and Wednesdays at "
        "11:30 in the Engineering Building, room 101. Programming labs are held on Tuesdays "
        "from 2:30 to 4:20 in the basement computer lab, room E010. "
        "Assessment: six programming assignments (5% each, 30% in total), a term project "
        "(a proposal worth 5% and the final project worth 15%), a midterm exam (20%) and a "
        "final exam (30%). Assignments are submitted to the autograder by 11:59 pm.",
        "Week-by-week schedule, part 1. "
        "Week 1 (Sep 7): getting started with Python. "
        "Week 2 (Sep 13): variables, expressions and input. Assignment 1 due Friday, "
        "September 17. "
        "Week 3 (Sep 20): conditionals. "
        "Week 4 (Sep 27): loops. Assignment 2 due Friday, October 1. "
        "Week 5 (Oct 4): functions. "
        "Week 6 (Oct 11): no lecture on Monday (Thanksgiving). The midterm exam is on "
        "Wednesday, October 13, in class; it covers weeks 1 to 5. Assignment 3 was originally "
        "due on Friday, October 15, but because of the midterm it is now due on Monday, "
        "October 18. "
        "Week 7 (Oct 18): strings and text processing.",
        "Week-by-week schedule, part 2. "
        "Week 8 (Oct 25): lists. Assignment 4 due Friday, October 29. "
        "Week 9 (Nov 1): dictionaries. The project proposal is due on Friday, November 5: one "
        "page describing what your program will do. "
        "Week 10 (Nov 8): fall break, no lectures and no labs. "
        "Week 11 (Nov 15): files and exceptions. Assignment 5 due Friday, November 19. "
        "Week 12 (Nov 22): simple classes. "
        "Week 13 (Nov 29): testing and debugging. Assignment 6 due Friday, December 3. "
        "Week 14 (Dec 6): the final project is due on Wednesday, December 8, with a short demo "
        "in your lab section. "
        "Final exam: Thursday, December 16, from 2:00 to 5:00 pm, in the Field House.",
    ),
    deadlines=(
        ExpectedDeadline(("assignment", "1"), date(2027, 9, 17), 5),
        ExpectedDeadline(("assignment", "2"), date(2027, 10, 1), 5),
        ExpectedDeadline(("midterm",), date(2027, 10, 13), 20),
        ExpectedDeadline(("assignment", "3"), date(2027, 10, 18), 5),  # the moved date
        ExpectedDeadline(("assignment", "4"), date(2027, 10, 29), 5),
        ExpectedDeadline(("proposal",), date(2027, 11, 5), 5),
        ExpectedDeadline(("assignment", "5"), date(2027, 11, 19), 5),
        ExpectedDeadline(("assignment", "6"), date(2027, 12, 3), 5),
        ExpectedDeadline(("project",), date(2027, 12, 8), 15),
        ExpectedDeadline(("final",), date(2027, 12, 16), 30),
    ),
)

# --- 4. Bullet list, winter term ---

MICROECONOMICS = Syllabus(
    course="ECON 2100",
    term=WINTER_2028,
    pages=(
        "ECON 2100 Intermediate Microeconomics. Winter 2028, January 10 to April 28, 2028. "
        "Instructor: Dr. S. Achebe-Ward (fictional). Prerequisite: ECON 1000 (Principles of "
        "Economics) with a grade of C or better. Lectures: Tuesdays and Thursdays, 10:00 to "
        "11:20, in the Commerce Building, room 210. "
        "Grading: four problem sets (5% each, 20% in total), a term paper (20%), Midterm 1 "
        "(15%), Midterm 2 (15%) and a final exam (30%). The term paper also requires a topic "
        "proposal, which is required but ungraded.",
        "Key dates. "
        "- Problem set 1: due Friday, January 28. "
        "- Midterm 1: Friday, February 11, in class. "
        "- Reading week: February 14 to 18, no classes. "
        "- Problem set 2: due Friday, February 25. "
        "- Term paper proposal: due Friday, March 3 (required, not graded). "
        "- Problem set 3: due Friday, March 10. "
        "- Guest lecture on behavioural economics by a visiting speaker: Friday, March 17 "
        "(optional, not assessed). "
        "- Midterm 2: Friday, March 24, in class. "
        "- Problem set 4: due Friday, April 7. "
        "- Term paper: due Wednesday, April 12. "
        "- Final exam: Saturday, April 22, 9:00 am, in the Main Hall.",
        "Policies. Problem sets are submitted on the course website by 10 pm on the due date; "
        "no late problem sets are accepted, because solutions are posted the next morning. "
        "The term paper is 3,000 words and must analyse a real market using the models from "
        "class. "
        "If you miss a midterm, you must contact the instructor within 48 hours and provide "
        "documentation; the weight of a missed midterm is then moved to the final exam. "
        "Calculators are allowed on all exams. Office hours: Tuesdays from 1 to 3 pm in "
        "room 402.",
    ),
    deadlines=(
        ExpectedDeadline(("problem set", "1"), date(2028, 1, 28), 5),
        ExpectedDeadline(("midterm", "1"), date(2028, 2, 11), 15),
        ExpectedDeadline(("problem set", "2"), date(2028, 2, 25), 5),
        ExpectedDeadline(("proposal",), date(2028, 3, 3), None),
        ExpectedDeadline(("problem set", "3"), date(2028, 3, 10), 5),
        ExpectedDeadline(("midterm", "2"), date(2028, 3, 24), 15),
        ExpectedDeadline(("problem set", "4"), date(2028, 4, 7), 5),
        ExpectedDeadline(("paper",), date(2028, 4, 12), 20),
        ExpectedDeadline(("final",), date(2028, 4, 22), 30),
    ),
)

# --- 5. Mixed: prose plus a short table ---

PHILOSOPHY = Syllabus(
    course="PHIL 1000",
    term=WINTER_2028,
    pages=(
        "PHIL 1000 Introduction to Philosophy. Winter 2028. Instructor: Dr. M. Castellanos "
        "(fictional). Lectures are on Mondays and Wednesdays from 3:00 to 4:20 in the "
        "Humanities Building, room 150; tutorials meet on Fridays. We read short classic and "
        "contemporary texts on knowledge, mind, free will and ethics. "
        "Evaluation: four reading responses (5% each, 20% in total), a midterm test (20%), a "
        "group presentation (10%), an argument analysis essay (20%) and a final exam (30%).",
        "Reading responses are short written replies (about 500 words) to the week's reading. "
        "They are due at the start of tutorial on the following Fridays. "
        "Response | Due date. "
        "Reading response 1 | Friday, January 21. "
        "Reading response 2 | Friday, February 4. "
        "Reading response 3 | Friday, March 3. "
        "Reading response 4 | Friday, March 17. "
        "Other assessments. The midterm test is on Wednesday, February 9, during the lecture. "
        "Group presentations take place in tutorial on Friday, March 31. The argument analysis "
        "essay is due on Wednesday, March 22. The final exam is on Thursday, April 20, from "
        "7:00 to 10:00 pm.",
        "Essay guidelines. The argument analysis essay should be 1,500 to 2,000 words. Choose "
        "one argument from the readings, reconstruct it as numbered premises and a conclusion, "
        "and evaluate it. Use Chicago style for citations. "
        "Extensions are granted only for documented emergencies; otherwise late essays lose 5% "
        "per day. "
        "Office hours: Mondays from 1 to 2:30 pm in room 412, or by appointment.",
    ),
    deadlines=(
        ExpectedDeadline(("response", "1"), date(2028, 1, 21), 5),
        ExpectedDeadline(("response", "2"), date(2028, 2, 4), 5),
        ExpectedDeadline(("midterm",), date(2028, 2, 9), 20),
        ExpectedDeadline(("response", "3"), date(2028, 3, 3), 5),
        ExpectedDeadline(("response", "4"), date(2028, 3, 17), 5),
        ExpectedDeadline(("essay",), date(2028, 3, 22), 20),
        ExpectedDeadline(("presentation",), date(2028, 3, 31), 10),
        ExpectedDeadline(("final",), date(2028, 4, 20), 30),
    ),
)

SYLLABI: tuple[Syllabus, ...] = (
    CHEMISTRY,
    CREATIVE_WRITING,
    PROGRAMMING,
    MICROECONOMICS,
    PHILOSOPHY,
)

# --- 40 questions: 32 answerable (expected course and page), 8 unanswerable ---

QUESTIONS: tuple[Question, ...] = (
    # CHEM 1100
    Question(
        "What percentage of the grade is the CHEM 1100 final exam worth?", "CHEM 1100", (1, 2)
    ),
    Question("When is the second midterm in General Chemistry?", "CHEM 1100", (2,)),
    Question("What happens to late lab reports in CHEM 1100?", "CHEM 1100", (3,)),
    Question("What kind of calculator can I use on chemistry exams?", "CHEM 1100", (3,)),
    Question("When are Dr. Moreau's office hours?", "CHEM 1100", (3,)),
    Question("Is there a General Chemistry class on Thanksgiving Monday?", "CHEM 1100", (2,)),
    Question("Which textbook do I need for CHEM 1100?", "CHEM 1100", (1,)),
    # ENGL 2040
    Question("How long should the stories be in Creative Writing?", "ENGL 2040", (3,)),
    Question("When is the poetry chapbook due in ENGL 2040?", "ENGL 2040", (2,)),
    Question("How much is the final portfolio worth in ENGL 2040?", "ENGL 2040", (1,)),
    Question("How do I ask for an extension in Creative Writing?", "ENGL 2040", (3,)),
    Question("Do I have to read at the public reading at the campus bookstore?", "ENGL 2040", (2,)),
    Question("How many poems go in the ENGL 2040 chapbook?", "ENGL 2040", (3,)),
    # CS 1300
    Question("When is CS 1300 Assignment 3 due?", "CS 1300", (2,)),
    Question("Which programming language does Introduction to Programming use?", "CS 1300", (1,)),
    Question("When is the CS 1300 final exam?", "CS 1300", (3,)),
    Question("How much is the CS 1300 project proposal worth?", "CS 1300", (1,)),
    Question("Are there CS 1300 labs during fall break?", "CS 1300", (3,)),
    Question("When are the programming labs held in CS 1300?", "CS 1300", (1,)),
    Question("What does the CS 1300 midterm cover?", "CS 1300", (2,)),
    # ECON 2100
    Question("When is the ECON 2100 term paper proposal due?", "ECON 2100", (2,)),
    Question("Is the microeconomics term paper proposal graded?", "ECON 2100", (1, 2)),
    Question("What is the prerequisite for ECON 2100?", "ECON 2100", (1,)),
    Question("By what time are ECON 2100 problem sets due?", "ECON 2100", (3,)),
    Question("What happens if I miss a midterm in Intermediate Microeconomics?", "ECON 2100", (3,)),
    Question("When is the guest lecture in ECON 2100?", "ECON 2100", (2,)),
    # PHIL 1000
    Question("How long should the PHIL 1000 argument analysis essay be?", "PHIL 1000", (3,)),
    Question(
        "When is the third reading response due in Introduction to Philosophy?", "PHIL 1000", (2,)
    ),
    Question("Which citation style should I use for the philosophy essay?", "PHIL 1000", (3,)),
    Question("When are the group presentations in PHIL 1000?", "PHIL 1000", (2,)),
    Question("How much is the PHIL 1000 midterm test worth?", "PHIL 1000", (1,)),
    Question("Where are the PHIL 1000 lectures held?", "PHIL 1000", (1,)),
    # Unanswerable: the answer is in none of the documents.
    Question("What is the campus parking policy?"),
    Question("When is the BIOL 2200 lab practical?"),
    Question("Who is the teaching assistant for ECON 2100?"),
    Question("What is the attendance policy for CHEM 1100?"),
    Question("Can I bring a cheat sheet to the CS 1300 final exam?"),
    Question("What is the word limit for ECON 2100 problem sets?"),
    Question("When is the PHIL 1000 field trip?"),
    Question("How many credits is CHEM 1100 worth?"),
)
