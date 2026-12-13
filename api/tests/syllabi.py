"""Three fictional, labelled syllabi for deadline-extraction tests.

All names and content are made up. Each syllabus uses a different layout (schedule table,
prose, week-by-week list) and includes dates that are NOT deadlines (holidays, office
hours), so extraction is tested for recall and for not inventing items.
"""

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True, slots=True)
class Label:
    """An expected deadline: the title must contain every keyword (case-insensitive)."""

    keywords: tuple[str, ...]
    due: date
    weight: float | None = None


@dataclass(frozen=True, slots=True)
class Syllabus:
    course: str
    term: tuple[date, date]
    pages: list[str]
    labels: list[Label] = field(default_factory=list)


ECOLOGY = Syllabus(
    course="BIO 1500",
    term=(date(2027, 1, 11), date(2027, 4, 30)),
    pages=[
        "BIO 1500 Introduction to Ecology. Spring 2027 term, January 11 to April 30, 2027. "
        "Instructor: Dr. R. Okafor (fictional). Lectures Monday and Wednesday 10:00-11:20. "
        "Grading: six lab reports worth 5% each (30% in total), a midterm exam worth 25%, a "
        "field project report worth 20%, and a final exam worth 25%. "
        "There are no classes during reading week, February 15 to 19.",
        "Schedule of assessments. Date | Item | Weight. "
        "Fri Jan 22 | Lab report 1 due | 5%. "
        "Fri Feb 5 | Lab report 2 due | 5%. "
        "Fri Feb 26 | Lab report 3 due | 5%. "
        "Wed Mar 3 | Midterm exam (in class) | 25%. "
        "Fri Mar 19 | Lab report 4 due | 5%. "
        "Fri Apr 2 | Lab report 5 due | 5%. "
        "Fri Apr 16 | Field project report due | 20%. "
        "Fri Apr 23 | Lab report 6 due | 5%. "
        "Wed Apr 28 | Final exam, 9:00 in the gym | 25%.",
        "Policies. Lab reports are submitted online by 11:59 pm on the due date. Late reports "
        "lose 10% per day. Office hours start on Tuesday, January 12, in room B210. "
        "Accommodations: contact the accessibility office by the end of January.",
    ],
    labels=[
        Label(("lab", "1"), date(2027, 1, 22), 5),
        Label(("lab", "2"), date(2027, 2, 5), 5),
        Label(("lab", "3"), date(2027, 2, 26), 5),
        Label(("midterm",), date(2027, 3, 3), 25),
        Label(("lab", "4"), date(2027, 3, 19), 5),
        Label(("lab", "5"), date(2027, 4, 2), 5),
        Label(("project",), date(2027, 4, 16), 20),
        Label(("lab", "6"), date(2027, 4, 23), 5),
        Label(("final",), date(2027, 4, 28), 25),
    ],
)

HISTORY = Syllabus(
    course="HIST 2300",
    term=(date(2027, 1, 12), date(2027, 4, 27)),
    pages=[
        "HIST 2300 Modern Europe, 1789 to 1945. Spring 2027. Classes run from January 12 to "
        "April 27, 2027, on Tuesdays and Thursdays. This course follows the political and "
        "social history of Europe from the French Revolution to the end of the Second World "
        "War. Your grade is made up of two response papers (15% each), an in-class midterm "
        "exam (20%), a research essay (30%) and a final exam (20%).",
        "Assignments. The first response paper, on the causes of the French Revolution, is "
        "due on Friday, February 5. The midterm exam will be written in class on Thursday, "
        "February 25. The second response paper, on industrialisation, is due on Friday, "
        "March 12. Before you start the research essay, email your topic to the instructor "
        "for approval by Monday, March 1; the topic approval is required but not graded. "
        "The research essay itself is due on Friday, April 9, by 5 pm.",
        "The final exam takes place on Thursday, April 22, at 2 pm in the main hall. "
        "Office hours begin on Monday, January 18. Papers submitted late lose one letter "
        "grade step per day. The university is closed on Friday, April 2 (Good Friday).",
    ],
    labels=[
        Label(("response", "1"), date(2027, 2, 5), 15),
        Label(("midterm",), date(2027, 2, 25), 20),
        Label(("topic",), date(2027, 3, 1), None),
        Label(("response", "2"), date(2027, 3, 12), 15),
        Label(("essay",), date(2027, 4, 9), 30),
        Label(("final",), date(2027, 4, 22), 20),
    ],
)

LINEAR_ALGEBRA = Syllabus(
    course="MATH 2150",
    term=(date(2027, 1, 11), date(2027, 4, 30)),
    pages=[
        "MATH 2150 Linear Algebra. Spring 2027 (January 11 to April 30, 2027). "
        "Assessment: four quizzes (5% each), four problem sets (5% each), Midterm 1 (15%), "
        "Midterm 2 (15%) and a final exam (30%). Quizzes are written in the Friday tutorial. "
        "Problem sets are due on Mondays at noon.",
        "Week-by-week schedule. "
        "Week 1 (Jan 11): vectors and linear combinations. "
        "Week 2 (Jan 18): systems of equations. Problem set 1 due Monday, January 25. "
        "Week 3 (Jan 25): row reduction. Quiz 1 on Friday, January 29. "
        "Week 4 (Feb 1): matrix algebra. "
        "Week 5 (Feb 8): inverses. Problem set 2 due Monday, February 8. Quiz 2 on Friday, "
        "February 12. "
        "Week 6 (Feb 15): reading week, no classes. "
        "Week 7 (Feb 22): Midterm 1 on Wednesday, February 24, covering weeks 1 to 5.",
        "Week 8 (Mar 1): determinants. Problem set 3 due Monday, March 8. "
        "Week 9 (Mar 8): vector spaces. Quiz 3 on Friday, March 12. "
        "Week 10 (Mar 15): bases and dimension. "
        "Week 11 (Mar 22): Midterm 2 on Wednesday, March 24, covering weeks 7 to 10. "
        "Week 12 (Mar 29): eigenvalues. Problem set 4 due Monday, April 5. "
        "Week 13 (Apr 5): diagonalisation. Quiz 4 on Friday, April 9. "
        "Final exam: Monday, April 26, 9:00 to 12:00. Office hours: Thursdays 3 to 4 pm.",
    ],
    labels=[
        Label(("problem set", "1"), date(2027, 1, 25), 5),
        Label(("quiz", "1"), date(2027, 1, 29), 5),
        Label(("problem set", "2"), date(2027, 2, 8), 5),
        Label(("quiz", "2"), date(2027, 2, 12), 5),
        Label(("midterm", "1"), date(2027, 2, 24), 15),
        Label(("problem set", "3"), date(2027, 3, 8), 5),
        Label(("quiz", "3"), date(2027, 3, 12), 5),
        Label(("midterm", "2"), date(2027, 3, 24), 15),
        Label(("problem set", "4"), date(2027, 4, 5), 5),
        Label(("quiz", "4"), date(2027, 4, 9), 5),
        Label(("final",), date(2027, 4, 26), 30),
    ],
)

ALL_SYLLABI = [ECOLOGY, HISTORY, LINEAR_ALGEBRA]
