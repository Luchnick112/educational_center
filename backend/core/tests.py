from datetime import datetime

from django.utils import timezone

from academics.models import (
    AttendanceStatus,
    EnrollmentStatus,
    Lesson,
    LessonStatus,
    StudentEnrollment,
    StudyGroup,
    StudyGroupFormat,
)
from academics.tests.base import AcademicBaseTestCase
from users.models import StudentProfile, User, UserRole


class MyGroupLessonsReportTests(AcademicBaseTestCase):
    def test_report_counts_present_completed_group_lessons_in_period(self):
        self.lesson.starts_at = timezone.make_aware(datetime(2026, 5, 10, 10, 0))
        self.lesson.status = LessonStatus.COMPLETED
        self.lesson.save(update_fields=['starts_at', 'status'])
        self.lesson.participants.update(attendance_status=AttendanceStatus.PRESENT)

        absent_lesson = Lesson.objects.create(
            group=self.group,
            starts_at=timezone.make_aware(datetime(2026, 5, 20, 10, 0)),
            status=LessonStatus.COMPLETED,
        )
        absent_lesson.participants.update(attendance_status=AttendanceStatus.ABSENT)

        later_present_lesson = Lesson.objects.create(
            group=self.group,
            starts_at=timezone.make_aware(datetime(2026, 5, 25, 10, 0)),
            status=LessonStatus.COMPLETED,
        )
        later_present_lesson.participants.update(attendance_status=AttendanceStatus.PRESENT)

        outside_lesson = Lesson.objects.create(
            group=self.group,
            starts_at=timezone.make_aware(datetime(2026, 6, 1, 10, 0)),
            status=LessonStatus.COMPLETED,
        )
        outside_lesson.participants.update(attendance_status=AttendanceStatus.PRESENT)

        individual_group = StudyGroup.objects.create(
            subject=self.subject,
            teacher=self.teacher,
            format=StudyGroupFormat.INDIVIDUAL,
            student_price=600,
        )
        individual_lesson = Lesson.objects.create(
            group=individual_group,
            starts_at=timezone.make_aware(datetime(2026, 5, 15, 10, 0)),
            status=LessonStatus.COMPLETED,
        )
        individual_lesson.participants.update(attendance_status=AttendanceStatus.PRESENT)

        unrelated_group = StudyGroup.objects.create(
            subject=self.subject,
            teacher=self.teacher,
            format=StudyGroupFormat.GROUP,
            student_price=600,
        )
        Lesson.objects.create(
            group=unrelated_group,
            starts_at=timezone.make_aware(datetime(2026, 5, 25, 10, 0)),
            status=LessonStatus.COMPLETED,
        )

        admin_user = User.objects.create_user(
            username='group_lessons_report_admin',
            email='group_lessons_report_admin@example.com',
            password='pass12345',
            role=UserRole.ADMIN,
            is_staff=True,
        )
        self.client.force_authenticate(admin_user)

        response = self.client.get(
            '/api/my/reports/',
            {
                'date_from': '2026-05-01',
                'date_to': '2026-05-31',
                'student': self.student.id,
                'teacher': self.teacher.id,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['period'], {'date_from': '2026-05-01', 'date_to': '2026-05-31'})
        self.assertEqual(len(response.data['results']), 1)
        self.assertEqual(
            response.data['results'][0],
            {
                'group': self.group.id,
                'group_name': self.group.name,
                'teacher': self.teacher.id,
                'teacher_name': self.teacher_user.get_full_name() or self.teacher_user.telegram_username or self.teacher_user.email,
                'student': self.student.id,
                'student_name': self.student_user.get_full_name() or self.student_user.telegram_username or self.student_user.email,
                'attended_lessons': 2,
                'first_attended_date': '2026-05-10',
                'last_attended_date': '2026-05-25',
                'total_lessons': 3,
            },
        )

    def test_teacher_cannot_report_on_unrelated_student(self):
        self.lesson.starts_at = timezone.make_aware(datetime(2026, 5, 10, 10, 0))
        self.lesson.status = LessonStatus.COMPLETED
        self.lesson.save(update_fields=['starts_at', 'status'])

        unrelated_student_user = User.objects.create_user(
            username='unrelated_report_student',
            email='unrelated_report_student@example.com',
            password='pass12345',
            role=UserRole.STUDENT,
        )
        unrelated_student = StudentProfile.objects.create(user=unrelated_student_user)
        StudentEnrollment.objects.create(
            group=self.group,
            student=unrelated_student,
            status=EnrollmentStatus.CANCELLED,
            start_date=timezone.localdate(),
            end_date=timezone.localdate(),
        )

        self.client.force_authenticate(self.teacher_user)
        response = self.client.get(
            '/api/my/reports/',
            {
                'date_from': '2026-05-01',
                'date_to': '2026-05-31',
                'student': unrelated_student.id,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['results'], [])
