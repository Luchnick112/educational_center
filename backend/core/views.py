from decimal import Decimal

from django.db.models import Count, Exists, Max, Min, OuterRef, Q, Sum
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from django.utils.dateparse import parse_date
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import (
    AttendanceStatus,
    EnrollmentStatus,
    Lesson,
    LessonConfirmation,
    LessonParticipant,
    LessonRescheduleRequest,
    LessonRescheduleStatus,
    LessonStatus,
    StudyGroupFormat,
)
from academics.serializers import LessonConfirmationSerializer, LessonSerializer
from finance.models import ChargeStatus, LessonTeacherPayout, ParentCharge, PayoutStatus, StudentPayment, TeacherPayment, TeacherPayout
from finance.serializers import (
    LessonTeacherPayoutSerializer,
    ParentChargeSerializer,
    StudentPaymentSerializer,
    TeacherPaymentSerializer,
    TeacherPayoutSerializer,
)
from users.models import StudentProfile, UserRole
from users.serializers import ParentProfileSerializer, StudentProfileSerializer
from .serializers import EmptyObjectSerializer, MeSerializer, MyPaymentsSerializer, NotificationSerializer


class MeView(APIView):
    permission_classes = (permissions.IsAuthenticated,)

    @extend_schema(responses=MeSerializer)
    def get(self, request):
        def _url(name: str) -> str:
            # Return relative URLs so the frontend can resolve them against its configured API base.
            # Absolute URLs make local dev annoying (localhost vs 127.0.0.1) and are not needed here.
            return reverse(name)

        def _find_my_resolvers():
            resolver = get_resolver()
            stack = [resolver]
            while stack:
                current = stack.pop()
                for pattern in getattr(current, "url_patterns", []):
                    if isinstance(pattern, URLResolver):
                        if pattern.namespace == "my":
                            yield pattern
                        stack.append(pattern)

        my_links = []
        # Discoverability: expose all "my:" endpoints from the URLconf.
        for my_resolver in _find_my_resolvers():
            for pattern in getattr(my_resolver, "url_patterns", []):
                if not isinstance(pattern, URLPattern):
                    continue
                name = getattr(pattern, "name", None)
                if not name or getattr(pattern, "pattern", None) is None or getattr(pattern.pattern, "converters", None):
                    continue
                my_links.append({"key": str(name).replace("-", "_"), "url": _url(f"my:{name}")})
        my_links.sort(key=lambda item: item["key"])

        return Response(
            {
                'id': request.user.id,
                'first_name': request.user.first_name,
                'last_name': request.user.last_name,
                'telegram_username': request.user.telegram_username or '',
                'email': request.user.email,
                'role': request.user.role,
                'is_staff': request.user.is_staff,
                'my': my_links,
            }
        )


class MyLessonsView(APIView):
    permission_classes = (permissions.IsAuthenticated,)

    @extend_schema(responses=LessonSerializer(many=True))
    def get(self, request):
        def positive_int(value, default, *, maximum=None):
            try:
                parsed = int(value)
            except (TypeError, ValueError):
                parsed = default
            parsed = max(parsed, 1)
            if maximum is not None:
                parsed = min(parsed, maximum)
            return parsed

        user = request.user
        queryset = Lesson.objects.none()

        if user.role == UserRole.STUDENT and hasattr(user, 'student_profile'):
            queryset = Lesson.objects.filter(participants__student=user.student_profile).distinct()
        elif user.role == UserRole.PARENT and hasattr(user, 'parent_profile'):
            queryset = Lesson.objects.filter(
                participants__student__parent_links__parent=user.parent_profile,
            ).distinct()
        elif user.role == UserRole.TEACHER and not user.is_staff and hasattr(user, 'teacher_profile'):
            queryset = Lesson.objects.filter(teacher=user.teacher_profile)
        elif user.is_staff or user.role == UserRole.ADMIN:
            queryset = Lesson.objects.all()

        date_from = parse_date(request.query_params.get('date_from', ''))
        date_to = parse_date(request.query_params.get('date_to', ''))
        group_id = request.query_params.get('group')
        group_format = request.query_params.get('group_format')
        teacher_id = request.query_params.get('teacher')
        student_id = request.query_params.get('student')
        has_group_format_filter = group_format in {StudyGroupFormat.INDIVIDUAL, StudyGroupFormat.GROUP}
        has_filter = (
            date_from is not None
            or date_to is not None
            or bool(group_id)
            or has_group_format_filter
            or bool(teacher_id)
            or bool(student_id)
        )

        if group_id:
            queryset = queryset.filter(group_id=group_id)
        if has_group_format_filter:
            queryset = queryset.filter(group__format=group_format)
        if teacher_id:
            queryset = queryset.filter(teacher_id=teacher_id)
        if student_id:
            present_student = LessonParticipant.objects.filter(
                lesson_id=OuterRef('pk'),
                student_id=student_id,
                attendance_status=AttendanceStatus.PRESENT,
            )
            queryset = queryset.filter(Exists(present_student))
        if date_from is not None:
            queryset = queryset.filter(starts_at__date__gte=date_from)
        if date_to is not None:
            queryset = queryset.filter(starts_at__date__lte=date_to)

        queryset = queryset.select_related('teacher_payout').annotate(
            lesson_teacher_payout_amount=Max(
                'teacher_payout__amount',
                filter=Q(teacher_payout__lesson_count=1),
            ),
            billed_amount_total=Sum('participants__billed_amount'),
            payroll_amount_total=Sum(
                'participants__payroll_amount',
                filter=Q(participants__attendance_status=AttendanceStatus.PRESENT),
            ),
        ).order_by('starts_at', 'id')

        uses_pagination = 'page' in request.query_params or 'page_size' in request.query_params
        if uses_pagination:
            page = positive_int(request.query_params.get('page'), 1)
            page_size = positive_int(request.query_params.get('page_size'), 20, maximum=100)
            count = queryset.count()
            end = count - (page - 1) * page_size
            start = max(end - page_size, 0)
            if end <= 0:
                start = 0
                end = 0
            summary_serializer = LessonSerializer(context={'request': request})
            summary_queryset = queryset.prefetch_related('participants')
            payroll_amount_total = Decimal('0.00')
            billed_amount_total = Decimal('0.00')
            for lesson in summary_queryset:
                payroll_amount_total += Decimal(str(summary_serializer.get_payroll_amount(lesson)))
                billed_amount_total += Decimal(str(summary_serializer.get_billed_amount(lesson)))
            serializer = LessonSerializer(queryset[start:end], many=True, context={'request': request})
            return Response(
                {
                    'count': count,
                    'page': page,
                    'page_size': page_size,
                    'payroll_amount_total': f'{payroll_amount_total:.2f}',
                    'billed_amount_total': f'{billed_amount_total:.2f}',
                    'results': serializer.data,
                }
            )

        if not has_filter:
            count = queryset.count()
            queryset = queryset[max(count - 20, 0):count]

        serializer = LessonSerializer(queryset, many=True, context={'request': request})
        return Response(serializer.data)


class MyGroupLessonsReportView(APIView):
    permission_classes = (permissions.IsAuthenticated,)

    @staticmethod
    def _parse_id(value):
        try:
            return int(value) if value not in (None, '') else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _profile_label(profile, fallback):
        user = profile.user
        full_name = user.get_full_name().strip()
        return full_name or user.telegram_username or user.email or f'{fallback} #{profile.id}'

    @staticmethod
    def _date_label(value):
        if value is None:
            return None
        if timezone.is_naive(value):
            return value.date().isoformat()
        return timezone.localtime(value).date().isoformat()

    def get(self, request):
        user = request.user
        if user.is_staff or user.role == UserRole.ADMIN:
            queryset = Lesson.objects.all()
        elif user.role == UserRole.TEACHER and hasattr(user, 'teacher_profile'):
            queryset = Lesson.objects.filter(teacher=user.teacher_profile, group__is_active=True)
        elif user.role == UserRole.STUDENT and hasattr(user, 'student_profile'):
            queryset = Lesson.objects.filter(
                group__enrollments__student=user.student_profile,
            ).distinct()
        elif user.role == UserRole.PARENT and hasattr(user, 'parent_profile'):
            queryset = Lesson.objects.filter(
                group__enrollments__student__parent_links__parent=user.parent_profile,
            ).distinct()
        else:
            queryset = Lesson.objects.none()

        queryset = queryset.filter(
            group__format=StudyGroupFormat.GROUP,
            status=LessonStatus.COMPLETED,
        )

        date_from = parse_date(request.query_params.get('date_from', ''))
        date_to = parse_date(request.query_params.get('date_to', ''))
        if date_from is not None:
            queryset = queryset.filter(starts_at__date__gte=date_from)
        if date_to is not None:
            queryset = queryset.filter(starts_at__date__lte=date_to)

        group_id = self._parse_id(request.query_params.get('group'))
        teacher_id = self._parse_id(request.query_params.get('teacher'))
        requested_student_id = self._parse_id(request.query_params.get('student'))

        if group_id is not None:
            queryset = queryset.filter(group_id=group_id)
        if teacher_id is not None:
            queryset = queryset.filter(teacher_id=teacher_id)

        selected_student_id = requested_student_id
        teacher_student_ids = None
        if user.role == UserRole.TEACHER and hasattr(user, 'teacher_profile'):
            teacher_student_ids = set(
                StudentProfile.objects.filter(
                    enrollments__group__teacher=user.teacher_profile,
                    enrollments__group__is_active=True,
                    enrollments__status=EnrollmentStatus.ACTIVE,
                    enrollments__end_date__isnull=True,
                    user__is_active=True,
                ).values_list('id', flat=True)
            )
        if user.role == UserRole.STUDENT and hasattr(user, 'student_profile'):
            selected_student_id = user.student_profile.id
        elif user.role == UserRole.PARENT and hasattr(user, 'parent_profile'):
            child_ids = list(
                user.parent_profile.student_links.values_list('student_id', flat=True)
            )
            if selected_student_id is not None and selected_student_id not in child_ids:
                selected_student_id = None
            elif selected_student_id is None and len(child_ids) == 1:
                selected_student_id = child_ids[0]

        selected_student = None
        if selected_student_id is not None:
            selected_student = StudentProfile.objects.select_related('user').filter(
                pk=selected_student_id,
                user__is_active=True,
            ).first()
        if selected_student is None:
            selected_student_id = None

        if selected_student_id is not None:
            queryset = queryset.filter(
                group__enrollments__student_id=selected_student_id,
            ).distinct()
            if teacher_student_ids is not None and selected_student_id not in teacher_student_ids:
                queryset = queryset.none()

        annotations = {
            'total_lessons': Count('pk', distinct=True),
        }
        if selected_student_id is not None:
            annotations['attended_lessons'] = Count(
                'pk',
                filter=Q(
                    participants__student_id=selected_student_id,
                    participants__attendance_status=AttendanceStatus.PRESENT,
                ),
                distinct=True,
            )
            annotations['first_attended_date'] = Min(
                'starts_at',
                filter=Q(
                    participants__student_id=selected_student_id,
                    participants__attendance_status=AttendanceStatus.PRESENT,
                ),
            )
            annotations['last_attended_date'] = Max(
                'starts_at',
                filter=Q(
                    participants__student_id=selected_student_id,
                    participants__attendance_status=AttendanceStatus.PRESENT,
                ),
            )

        rows = []
        for item in queryset.values(
            'group_id',
            'group__name',
            'teacher_id',
            'teacher__user__first_name',
            'teacher__user__last_name',
            'teacher__user__telegram_username',
            'teacher__user__email',
        ).annotate(**annotations).order_by(
            'group__name',
            'teacher__user__last_name',
            'teacher__user__first_name',
            'group_id',
            'teacher_id',
        ):
            teacher_name = ' '.join(
                part for part in (
                    item['teacher__user__first_name'],
                    item['teacher__user__last_name'],
                ) if part
            ).strip()
            teacher_name = (
                teacher_name
                or item['teacher__user__telegram_username']
                or item['teacher__user__email']
                or f"Викладач #{item['teacher_id']}"
            )
            rows.append(
                {
                    'group': item['group_id'],
                    'group_name': item['group__name'],
                    'teacher': item['teacher_id'],
                    'teacher_name': teacher_name,
                    'student': selected_student_id,
                    'student_name': self._profile_label(selected_student, 'Учень') if selected_student else None,
                    'attended_lessons': item.get('attended_lessons') if selected_student_id is not None else None,
                    'first_attended_date': self._date_label(item.get('first_attended_date')) if selected_student_id is not None else None,
                    'last_attended_date': self._date_label(item.get('last_attended_date')) if selected_student_id is not None else None,
                    'total_lessons': item['total_lessons'],
                }
            )

        return Response(
            {
                'period': {
                    'date_from': date_from.isoformat() if date_from else None,
                    'date_to': date_to.isoformat() if date_to else None,
                },
                'filters': {
                    'student': selected_student_id,
                    'teacher': teacher_id,
                    'group': group_id,
                },
                'results': rows,
            }
        )


class MyChildrenView(APIView):
    permission_classes = (permissions.IsAuthenticated,)

    @extend_schema(responses=StudentProfileSerializer(many=True))
    def get(self, request):
        user = request.user
        if user.role == UserRole.PARENT and hasattr(user, 'parent_profile'):
            students = [link.student for link in user.parent_profile.student_links.select_related('student', 'student__user')]
            serializer = StudentProfileSerializer(students, many=True)
            return Response(serializer.data)

        if user.is_staff or user.role == UserRole.ADMIN:
            serializer = StudentProfileSerializer(StudentProfile.objects.select_related('user').all(), many=True)
            return Response(serializer.data)

        return Response([])


class MyPaymentsView(APIView):
    permission_classes = (permissions.IsAuthenticated,)

    @extend_schema(responses=MyPaymentsSerializer)
    def get(self, request):
        user = request.user
        date_from = parse_date(request.query_params.get('date_from', ''))
        date_to = parse_date(request.query_params.get('date_to', ''))
        student_id = request.query_params.get('student')
        teacher_id = request.query_params.get('teacher')

        def apply_lesson_date_filters(queryset):
            if date_from is not None:
                queryset = queryset.filter(
                    Q(period_end_at__date__gte=date_from)
                    | Q(period_end_at__isnull=True, participant__lesson__starts_at__date__gte=date_from)
                )
            if date_to is not None:
                queryset = queryset.filter(
                    Q(period_end_at__date__lte=date_to)
                    | Q(period_end_at__isnull=True, participant__lesson__starts_at__date__lte=date_to)
                )
            return queryset

        def apply_lesson_payout_date_filters(queryset):
            if date_from is not None:
                queryset = queryset.filter(
                    Q(period_end_at__date__gte=date_from)
                    | Q(period_end_at__isnull=True, lesson__starts_at__date__gte=date_from)
                )
            if date_to is not None:
                queryset = queryset.filter(
                    Q(period_end_at__date__lte=date_to)
                    | Q(period_end_at__isnull=True, lesson__starts_at__date__lte=date_to)
                )
            return queryset

        def apply_payment_date_filters(queryset):
            if date_from is not None:
                queryset = queryset.filter(paid_at__gte=date_from)
            if date_to is not None:
                queryset = queryset.filter(paid_at__lte=date_to)
            return queryset

        def parse_id(value):
            try:
                return int(value) if value not in (None, '') else None
            except (TypeError, ValueError):
                return None

        def money(value: Decimal) -> str:
            return f'{value:.2f}'

        def profile_label(profile) -> str:
            profile_user = profile.user
            full_name = profile_user.get_full_name().strip()
            return full_name or profile_user.telegram_username or profile_user.email or f'#{profile.id}'

        def recompute_paid_debt_counts(rows, paid_amount: Decimal, sort_key):
            paid_remaining = paid_amount
            paid_count = 0
            debt_count = 0
            for row in sorted(rows, key=sort_key):
                amount = row.amount
                if paid_remaining >= amount:
                    paid_count += 1
                    paid_remaining -= amount
                else:
                    debt_count += 1
                    paid_remaining = Decimal('0.00')
            return paid_count, debt_count

        def payout_lesson_starts_at(payout):
            if payout.period_end_at is not None:
                return payout.period_end_at
            if isinstance(payout, LessonTeacherPayout):
                return payout.lesson.starts_at
            return payout.participant.lesson.starts_at

        def serialize_teacher_payouts(participant_payouts, lesson_payouts, teacher_payments=None):
            rows = (
                TeacherPayoutSerializer(participant_payouts, many=True).data
                + LessonTeacherPayoutSerializer(lesson_payouts, many=True).data
            )
            if teacher_payments is not None:
                payments_by_teacher = {}
                for payment in teacher_payments:
                    payments_by_teacher.setdefault(payment.teacher_id, []).append(
                        [payment.amount, payment.paid_at]
                    )
                for payments in payments_by_teacher.values():
                    payments.sort(key=lambda item: item[1])

                rows_by_teacher = {}
                for row in rows:
                    if row.get('teacher') is not None:
                        rows_by_teacher.setdefault(row['teacher'], []).append(row)
                for teacher_id, teacher_rows in rows_by_teacher.items():
                    remaining_payments = payments_by_teacher.get(teacher_id, [])
                    for row in sorted(
                        teacher_rows,
                        key=lambda item: (
                            item.get('invoice_date') or item.get('lesson_starts_at') or '',
                            item.get('id') or 0,
                        ),
                    ):
                        if row.get('status') == PayoutStatus.CANCELLED:
                            continue
                        amount = Decimal(str(row.get('amount') or '0.00'))
                        remaining_amount = amount
                        paid_amount = Decimal('0.00')
                        paid_at = None
                        for payment in remaining_payments:
                            if remaining_amount <= 0:
                                break
                            payment_amount = payment[0]
                            if payment_amount <= 0:
                                continue
                            applied_amount = min(payment_amount, remaining_amount)
                            payment[0] -= applied_amount
                            remaining_amount -= applied_amount
                            paid_amount += applied_amount
                            paid_at = payment[1]
                        if paid_amount >= amount:
                            row['status'] = PayoutStatus.PAID
                            row['paid_at'] = paid_at.isoformat() if paid_at else row.get('paid_at')
                        elif paid_amount > 0:
                            row['status'] = 'partial'
                            row['paid_at'] = paid_at.isoformat() if paid_at else row.get('paid_at')
            return sorted(
                rows,
                key=lambda item: (item.get('lesson_starts_at') or '', item.get('id') or 0),
                reverse=True,
            )

        if user.is_staff or user.role == UserRole.ADMIN:
            charges = apply_lesson_date_filters(
                ParentCharge.objects.select_related(
                    'parent__user',
                    'student__user',
                    'participant__lesson__group',
                )
            ).order_by('-issued_at')
            participant_payouts = apply_lesson_date_filters(
                TeacherPayout.objects.select_related(
                    'teacher__user',
                    'participant__lesson__group',
                    'participant__student__user',
                )
            ).order_by('-id')
            lesson_payouts = apply_lesson_payout_date_filters(
                LessonTeacherPayout.objects.select_related(
                    'teacher__user',
                    'lesson__group',
                )
            ).order_by('-id')
            student_payments = apply_payment_date_filters(
                StudentPayment.objects.select_related('student__user', 'created_by')
            ).order_by('-paid_at', '-id')
            teacher_payments = apply_payment_date_filters(
                TeacherPayment.objects.select_related('teacher__user', 'created_by')
            ).order_by('-paid_at', '-id')
            teacher_payments_all = TeacherPayment.objects.select_related(
                'teacher__user', 'created_by'
            ).order_by('paid_at', 'id')
            selected_student_id = parse_id(student_id)
            selected_teacher_id = parse_id(teacher_id)
            if selected_student_id is not None:
                charges = charges.filter(student_id=selected_student_id)
                student_payments = student_payments.filter(student_id=selected_student_id)
            if selected_teacher_id is not None:
                participant_payouts = participant_payouts.filter(teacher_id=selected_teacher_id)
                lesson_payouts = lesson_payouts.filter(teacher_id=selected_teacher_id)
                teacher_payments = teacher_payments.filter(teacher_id=selected_teacher_id)
                teacher_payments_all = teacher_payments_all.filter(teacher_id=selected_teacher_id)

            payouts = list(participant_payouts) + list(lesson_payouts)

            student_summaries = {}
            charges_by_student = {}
            for charge in charges:
                item = student_summaries.setdefault(
                    charge.student_id,
                    {
                        'student': charge.student_id,
                        'student_name': profile_label(charge.student),
                        'charged_amount': Decimal('0.00'),
                        'paid_amount': Decimal('0.00'),
                        'debt_amount': Decimal('0.00'),
                        'charge_count': 0,
                        'paid_count': 0,
                        'debt_count': 0,
                    },
                )
                if charge.status == ChargeStatus.CANCELLED:
                    continue
                charges_by_student.setdefault(charge.student_id, []).append(charge)
                item['charged_amount'] += charge.amount
                item['charge_count'] += 1

            for payment in student_payments:
                item = student_summaries.setdefault(
                    payment.student_id,
                    {
                        'student': payment.student_id,
                        'student_name': profile_label(payment.student),
                        'charged_amount': Decimal('0.00'),
                        'paid_amount': Decimal('0.00'),
                        'debt_amount': Decimal('0.00'),
                        'charge_count': 0,
                        'paid_count': 0,
                        'debt_count': 0,
                    },
                )
                item['paid_amount'] += payment.amount

            for item in student_summaries.values():
                item['debt_amount'] = max(item['charged_amount'] - item['paid_amount'], Decimal('0.00'))
                item['paid_count'], item['debt_count'] = recompute_paid_debt_counts(
                    charges_by_student.get(item['student'], []),
                    item['paid_amount'],
                    lambda charge: (charge.period_end_at or charge.participant.lesson.starts_at, charge.id),
                )

            teacher_summaries = {}
            payouts_by_teacher = {}
            for payout in payouts:
                item = teacher_summaries.setdefault(
                    payout.teacher_id,
                    {
                        'teacher': payout.teacher_id,
                        'teacher_name': profile_label(payout.teacher),
                        'accrued_amount': Decimal('0.00'),
                        'paid_amount': Decimal('0.00'),
                        'debt_amount': Decimal('0.00'),
                        'advance_amount': Decimal('0.00'),
                        'payout_count': 0,
                        'paid_count': 0,
                        'debt_count': 0,
                    },
                )
                if payout.status == PayoutStatus.CANCELLED:
                    continue
                payouts_by_teacher.setdefault(payout.teacher_id, []).append(payout)
                item['accrued_amount'] += payout.amount
                item['payout_count'] += 1

            for payment in teacher_payments_all:
                item = teacher_summaries.setdefault(
                    payment.teacher_id,
                    {
                        'teacher': payment.teacher_id,
                        'teacher_name': profile_label(payment.teacher),
                        'accrued_amount': Decimal('0.00'),
                        'paid_amount': Decimal('0.00'),
                        'debt_amount': Decimal('0.00'),
                        'advance_amount': Decimal('0.00'),
                        'payout_count': 0,
                        'paid_count': 0,
                        'debt_count': 0,
                    },
                )
                item['paid_amount'] += payment.amount

            for item in teacher_summaries.values():
                item['debt_amount'] = max(item['accrued_amount'] - item['paid_amount'], Decimal('0.00'))
                item['advance_amount'] = max(item['paid_amount'] - item['accrued_amount'], Decimal('0.00'))
                item['paid_count'], item['debt_count'] = recompute_paid_debt_counts(
                    payouts_by_teacher.get(item['teacher'], []),
                    item['paid_amount'],
                    lambda payout: (payout_lesson_starts_at(payout), payout.id),
                )

            def serialize_summary_rows(rows, amount_keys):
                serialized = []
                for row in rows:
                    item = dict(row)
                    for key in amount_keys:
                        item[key] = money(item[key])
                    serialized.append(item)
                return serialized

            student_rows = sorted(
                student_summaries.values(),
                key=lambda item: (item['debt_amount'], item['student_name']),
                reverse=True,
            )
            teacher_rows = sorted(
                teacher_summaries.values(),
                key=lambda item: (item['debt_amount'], item['teacher_name']),
                reverse=True,
            )

            return Response(
                {
                    'period': {
                        'date_from': date_from.isoformat() if date_from else None,
                        'date_to': date_to.isoformat() if date_to else None,
                    },
                    'charges': ParentChargeSerializer(charges, many=True).data,
                    'payouts': serialize_teacher_payouts(
                        participant_payouts,
                        lesson_payouts,
                        teacher_payments_all,
                    ),
                    'student_payments': StudentPaymentSerializer(student_payments, many=True).data,
                    'teacher_payments': TeacherPaymentSerializer(teacher_payments, many=True).data,
                    'teacher_payments_all': TeacherPaymentSerializer(teacher_payments_all, many=True).data,
                    'student_summaries': serialize_summary_rows(
                        student_rows,
                        ('charged_amount', 'paid_amount', 'debt_amount'),
                    ),
                    'teacher_summaries': serialize_summary_rows(
                        teacher_rows,
                        ('accrued_amount', 'paid_amount', 'debt_amount', 'advance_amount'),
                    ),
                }
            )

        if user.role == UserRole.PARENT and hasattr(user, 'parent_profile'):
            charges = apply_lesson_date_filters(
                ParentCharge.objects.select_related(
                    'parent__user',
                    'student__user',
                    'participant__lesson__group',
                ).filter(parent=user.parent_profile)
            ).order_by('-issued_at')
            student_payments = apply_payment_date_filters(
                StudentPayment.objects.select_related('student__user', 'created_by').filter(
                    student__parent_links__parent=user.parent_profile,
                )
            ).order_by('-paid_at', '-id').distinct()
            return Response(
                {
                    'charges': ParentChargeSerializer(charges, many=True).data,
                    'payouts': [],
                    'student_payments': StudentPaymentSerializer(student_payments, many=True).data,
                    'teacher_payments': [],
                }
            )
        if user.role == UserRole.TEACHER and hasattr(user, 'teacher_profile'):
            participant_payouts = apply_lesson_date_filters(
                TeacherPayout.objects.select_related(
                    'teacher__user',
                    'participant__lesson__group',
                    'participant__student__user',
                ).filter(teacher=user.teacher_profile)
            ).order_by('-id')
            lesson_payouts = apply_lesson_payout_date_filters(
                LessonTeacherPayout.objects.select_related(
                    'teacher__user',
                    'lesson__group',
                ).filter(teacher=user.teacher_profile)
            ).order_by('-id')
            teacher_payments = apply_payment_date_filters(
                TeacherPayment.objects.select_related('teacher__user', 'created_by').filter(teacher=user.teacher_profile)
            ).order_by('-paid_at', '-id')
            teacher_payments_all = TeacherPayment.objects.select_related(
                'teacher__user', 'created_by'
            ).filter(teacher=user.teacher_profile).order_by('paid_at', 'id')
            return Response(
                {
                    'charges': [],
                    'payouts': serialize_teacher_payouts(
                        participant_payouts,
                        lesson_payouts,
                        teacher_payments_all,
                    ),
                    'student_payments': [],
                    'teacher_payments': TeacherPaymentSerializer(teacher_payments, many=True).data,
                    'teacher_payments_all': TeacherPaymentSerializer(teacher_payments_all, many=True).data,
                }
            )
        if user.role == UserRole.STUDENT and hasattr(user, 'student_profile'):
            charges = apply_lesson_date_filters(
                ParentCharge.objects.select_related(
                    'parent__user',
                    'student__user',
                    'participant__lesson__group',
                ).filter(student=user.student_profile)
            ).order_by('-issued_at')
            student_payments = apply_payment_date_filters(
                StudentPayment.objects.select_related('student__user', 'created_by').filter(student=user.student_profile)
            ).order_by('-paid_at', '-id')
            return Response(
                {
                    'charges': ParentChargeSerializer(charges, many=True).data,
                    'payouts': [],
                    'student_payments': StudentPaymentSerializer(student_payments, many=True).data,
                    'teacher_payments': [],
                }
            )
        return Response({'charges': [], 'payouts': [], 'student_payments': [], 'teacher_payments': []})


class MyConfirmationsView(APIView):
    permission_classes = (permissions.IsAuthenticated,)

    @extend_schema(responses=LessonConfirmationSerializer(many=True))
    def get(self, request):
        user = request.user
        queryset = LessonConfirmation.objects.none()

        if user.role == UserRole.STUDENT and hasattr(user, 'student_profile'):
            queryset = LessonConfirmation.objects.filter(
                participant__student=user.student_profile,
                requested_from='student',
            )
        elif user.role == UserRole.PARENT and hasattr(user, 'parent_profile'):
            queryset = LessonConfirmation.objects.filter(
                participant__student__parent_links__parent=user.parent_profile,
                requested_from='parent',
            ).distinct()
        elif user.role == UserRole.TEACHER and not user.is_staff and hasattr(user, 'teacher_profile'):
            queryset = LessonConfirmation.objects.filter(
                participant__lesson__teacher=user.teacher_profile,
                requested_from='teacher',
            )
        elif user.is_staff or user.role == UserRole.ADMIN:
            queryset = LessonConfirmation.objects.all()

        serializer = LessonConfirmationSerializer(queryset.order_by('-id')[:50], many=True)
        return Response(serializer.data)


class MyNotificationsView(APIView):
    permission_classes = (permissions.IsAuthenticated,)

    @extend_schema(responses=NotificationSerializer(many=True))
    def get(self, request):
        user = request.user
        notifications = []

        def add(kind, item_id, title, message, url, created_at=None):
            notifications.append(
                {
                    'id': f'{kind}:{item_id}',
                    'kind': kind,
                    'title': title,
                    'message': message,
                    'url': url,
                    'created_at': created_at,
                }
            )

        def uncovered_student_charges(charges, payments):
            paid_by_student = {}
            for payment in payments:
                paid_by_student[payment.student_id] = (
                    paid_by_student.get(payment.student_id, Decimal('0.00')) + payment.amount
                )

            charges_by_student = {}
            for charge in charges:
                if charge.status == ChargeStatus.CANCELLED:
                    continue
                charges_by_student.setdefault(charge.student_id, []).append(charge)

            uncovered = []
            for student_id, student_charges in charges_by_student.items():
                paid_remaining = paid_by_student.get(student_id, Decimal('0.00'))
                for charge in sorted(
                    student_charges,
                    key=lambda item: (item.period_end_at or item.participant.lesson.starts_at, item.id),
                ):
                    if paid_remaining >= charge.amount:
                        paid_remaining -= charge.amount
                    elif charge.status == ChargeStatus.PAID:
                        continue
                    else:
                        uncovered.append(charge)
                        paid_remaining = Decimal('0.00')
            return uncovered

        def group_billing_created_at(payout):
            return payout.approved_at or payout.period_end_at or payout.lesson.starts_at

        def money(value: Decimal) -> str:
            return f'{value:.2f}'

        def profile_label(profile) -> str:
            profile_user = profile.user
            full_name = profile_user.get_full_name().strip()
            return full_name or profile_user.telegram_username or profile_user.email or f'#{profile.id}'

        def group_billing_message(payout, *, include_teacher=False):
            group = payout.lesson.group
            teacher_part = ''
            if include_teacher:
                teacher_part = f' Викладач: {profile_label(payout.teacher)}.'
            return (
                f'Група {group.name}: створено рахунок за {payout.lesson_count} завершених уроків.'
                f' Сума викладачу: {money(payout.amount)}.{teacher_part}'
            )

        def group_billing_payouts(queryset):
            return queryset.select_related(
                'teacher__user',
                'lesson',
                'lesson__group',
            ).filter(
                lesson_count__gte=10,
                status=PayoutStatus.DRAFT,
            ).order_by('-period_end_at', '-id')[:10]

        if user.role == UserRole.STUDENT and hasattr(user, 'student_profile'):
            charges = ParentCharge.objects.select_related('participant__lesson__group').filter(student=user.student_profile)
            payments = StudentPayment.objects.filter(student=user.student_profile)
            for charge in uncovered_student_charges(charges, payments):
                add(
                    'payment',
                    charge.id,
                    'Є неоплачений платіж',
                    f'Платіж на суму {charge.amount} очікує оплати.',
                    '/my/payments',
                    charge.issued_at,
                )

        elif user.role == UserRole.PARENT and hasattr(user, 'parent_profile'):
            reschedules = LessonRescheduleRequest.objects.filter(
                student__parent_links__parent=user.parent_profile,
                status=LessonRescheduleStatus.PENDING_PARENT,
            ).select_related('lesson').distinct()
            for reschedule in reschedules:
                add(
                    'reschedule',
                    reschedule.id,
                    'Підтвердіть перенесення уроку',
                    f'Учень запросив перенесення уроку #{reschedule.lesson_id}.',
                    f'/my/lessons?lesson={reschedule.lesson_id}',
                    reschedule.created_at,
                )

            charges = ParentCharge.objects.select_related('participant__lesson__group').filter(parent=user.parent_profile)
            payments = StudentPayment.objects.filter(
                student__parent_links__parent=user.parent_profile,
            ).distinct()
            for charge in uncovered_student_charges(charges, payments):
                add(
                    'payment',
                    charge.id,
                    'Є неоплачений платіж',
                    f'Платіж на суму {charge.amount} очікує оплати.',
                    '/my/payments',
                    charge.issued_at,
                )

        elif user.role == UserRole.TEACHER and not user.is_staff and hasattr(user, 'teacher_profile'):
            reschedules = LessonRescheduleRequest.objects.filter(
                lesson__teacher=user.teacher_profile,
                status=LessonRescheduleStatus.PARENT_CONFIRMED,
            ).select_related('lesson')
            for reschedule in reschedules:
                add(
                    'reschedule',
                    reschedule.id,
                    'Потрібно перенести урок',
                    f'Батьки підтвердили перенесення уроку #{reschedule.lesson_id}.',
                    f'/my/lessons?lesson={reschedule.lesson_id}',
                    reschedule.parent_confirmed_at or reschedule.created_at,
                )

            payouts = TeacherPayout.objects.filter(
                teacher=user.teacher_profile,
                status=PayoutStatus.APPROVED,
            )
            lesson_payouts = LessonTeacherPayout.objects.filter(
                teacher=user.teacher_profile,
                status=PayoutStatus.APPROVED,
            )
            for payout in list(payouts) + list(lesson_payouts):
                add(
                    'payout',
                    payout.id,
                    'Є виплата в обробці',
                    f'Виплата на суму {payout.amount} має статус {payout.status}.',
                    '/my/payments',
                    payout.approved_at,
                )

            for payout in group_billing_payouts(
                LessonTeacherPayout.objects.filter(teacher=user.teacher_profile)
            ):
                add(
                    'group_billing',
                    f'teacher:{payout.id}',
                    'Створено рахунок за групові уроки',
                    group_billing_message(payout),
                    '/my/payments',
                    group_billing_created_at(payout),
                )

            teacher_payments = TeacherPayment.objects.filter(
                teacher=user.teacher_profile,
            ).select_related('teacher').order_by('-created_at')[:10]
            for payment in teacher_payments:
                add(
                    'teacher_payment',
                    payment.id,
                    'Надійшла виплата',
                    f'Вам внесено виплату {payment.amount} від {payment.paid_at}.',
                    '/my/payments',
                    payment.created_at,
                )

        elif user.is_staff or user.role == UserRole.ADMIN:
            reschedules = LessonRescheduleRequest.objects.filter(
                status__in=(LessonRescheduleStatus.PENDING_PARENT, LessonRescheduleStatus.PARENT_CONFIRMED),
            ).select_related('lesson')
            for reschedule in reschedules:
                add(
                    'reschedule',
                    reschedule.id,
                    'Активний запит на перенесення',
                    f'Урок #{reschedule.lesson_id}: {reschedule.status}.',
                    f'/my/lessons?lesson={reschedule.lesson_id}',
                    reschedule.updated_at,
                )

            for payout in group_billing_payouts(LessonTeacherPayout.objects.all()):
                add(
                    'group_billing',
                    f'admin:{payout.id}',
                    'Створено групові рахунки',
                    group_billing_message(payout, include_teacher=True),
                    '/my/payments',
                    group_billing_created_at(payout),
                )

        notifications.sort(key=lambda item: str(item.get('created_at') or ''), reverse=True)
        serializer = NotificationSerializer(notifications[:20], many=True)
        return Response(serializer.data)


class MyChildrenSummaryView(APIView):
    permission_classes = (permissions.IsAuthenticated,)

    @extend_schema(
        responses={
            200: ParentProfileSerializer,
            204: EmptyObjectSerializer,
        }
    )
    def get(self, request):
        user = request.user
        if user.role == UserRole.PARENT and hasattr(user, 'parent_profile'):
            serializer = ParentProfileSerializer(user.parent_profile)
            return Response(serializer.data)
        return Response({})
