export type UserRole = 'admin' | 'teacher' | 'student' | 'parent' | string

export type MeResponse = {
  id: number
  first_name: string
  last_name: string
  telegram_username?: string
  email: string
  phone?: string
  role: UserRole
  is_staff: boolean
  my?: Array<{ key: string; url: string }>
}

export type DashboardResponse = {
  user: MeResponse
  role: UserRole
  stats: Record<string, number>
}

export type UserAccount = {
  id: number
  first_name: string
  last_name: string
  telegram_username?: string | null
  email: string
  phone?: string
  role: UserRole
  is_active: boolean
}

export type Lesson = {
  id: number
  status: string
  starts_at: string
  notes?: string
  group: number
  teacher?: number
  payroll_amount?: string
  billed_amount?: string
  can_request_reschedule?: boolean
  participants?: LessonParticipant[]
}

export type LessonParticipant = {
  id: number
  student: number
  student_first_name?: string
  student_last_name?: string
  attendance_status: 'pending' | 'present' | 'absent' | string
  billed_amount?: string
  payroll_amount?: string
}

export type LessonPage = {
  count: number
  page: number
  page_size: number
  payroll_amount_total?: string | number
  billed_amount_total?: string | number
  results: Lesson[]
}

export type StudyGroup = {
  id: number
  name?: string
  format?: string | null
  completed_lessons_count?: number | null
  lessons_until_next_billing?: number | null
  subject?: number
  teacher?: number | null
  student_price?: string
  teacher_rate?: string | number | null
  is_active?: boolean
}

export type GroupPricing = {
  id: number
  group: number
  group_name?: string
  student_price: string | number
  teacher_rate: string | number
  effective_from: string
  created_at?: string
}

export type GroupAttendanceRate = {
  id: number
  group: number
  group_name?: string
  present_count: number
  teacher_rate: string | number
  effective_from: string
  created_at?: string
}

export type Subject = {
  id: number
  name: string
}

export type ProfileOption = {
  id: number
  user_detail?: {
    first_name?: string
    last_name?: string
    email?: string
    telegram_username?: string
  }
}

export type Enrollment = {
  id: number
  group: number
  student: number
  status: string
  end_date?: string | null
}

export type GroupLessonsReportRow = {
  group: number
  group_name: string
  teacher: number
  teacher_name: string
  student: number | null
  student_name: string | null
  attended_lessons: number | null
  first_attended_date: string | null
  last_attended_date: string | null
  total_lessons: number
}

export type GroupLessonsReportResponse = {
  period: { date_from: string | null; date_to: string | null }
  results: GroupLessonsReportRow[]
}

export type Student = {
  id: number
  user_detail?: {
    first_name?: string
    last_name?: string
    email?: string
    telegram_username?: string
  }
}

export type Charge = {
  id: number
  student?: number
  status: string
  amount: string
  student_name?: string
  group_name?: string
  invoice_date?: string
  lesson_starts_at?: string
  issued_at?: string
  paid_at?: string | null
}

export type Payout = {
  id: number
  payout_type?: string
  status: string
  amount: string
  teacher_name?: string
  student_name?: string
  lesson_starts_at?: string
  group_name?: string
  invoice_date?: string
  teacher?: number
}

export type StudentPayment = {
  id: number
  student: number
  student_name?: string
  amount: string
  paid_at: string
  comment?: string
}

export type TeacherPayment = {
  id: number
  teacher: number
  teacher_name?: string
  amount: string
  paid_at: string
  comment?: string
}

export type TeacherPaymentAllocationPreview = {
  teacher: number
  amount: string
  allocated_amount: string
  advance_amount: string
  selected_count: number
  payouts: Payout[]
  candidates?: Payout[]
  payment?: TeacherPayment
}

export type StudentSummary = {
  student: number
  student_name: string
  charged_amount: string
  paid_amount: string
  debt_amount: string
}

export type TeacherSummary = {
  teacher: number
  teacher_name: string
  accrued_amount: string
  paid_amount: string
  debt_amount: string
  advance_amount?: string
}

export type PaymentsResponse = {
  charges?: Charge[]
  payouts?: Payout[]
  student_summaries?: StudentSummary[]
  teacher_summaries?: TeacherSummary[]
  student_payments?: StudentPayment[]
  teacher_payments?: TeacherPayment[]
  teacher_payments_all?: TeacherPayment[]
}
