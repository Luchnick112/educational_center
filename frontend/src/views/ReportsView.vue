<template>
  <AppShell title="Звіти">
    <div class="panel filters-panel">
      <div class="panel__title">Кількість занять в групі</div>
      <form class="filters" @submit.prevent="loadReport">
        <label class="field">
          <span class="field__label">З</span>
          <input v-model="filters.date_from" class="input" type="date" />
        </label>
        <label class="field">
          <span class="field__label">До</span>
          <input v-model="filters.date_to" class="input" type="date" />
        </label>
        <SearchableSelect v-model="filters.student" label="Учень" :options="studentFilterOptions" />
        <SearchableSelect
          v-model="filters.teacher"
          label="Викладач"
          :options="teacherFilterOptions"
        />
        <SearchableSelect v-model="filters.group" label="Група" :options="groupFilterOptions" />
        <button class="btn" type="submit" :disabled="loading">Оновити</button>
        <button class="btn btn--ghost" type="button" :disabled="loading" @click="clearFilters">
          Скинути
        </button>
      </form>
      <div v-if="error" class="error">{{ error }}</div>
      <div v-else-if="!filters.student && canChooseStudent" class="field-hint">
        Оберіть учня, щоб побачити кількість занять, на яких він був присутній.
      </div>
    </div>

    <div class="panel">
      <div class="report-header">
        <div class="panel__title">Результати</div>
        <div v-if="report.period.date_from || report.period.date_to" class="report-period">
          {{ report.period.date_from || 'початок' }} — {{ report.period.date_to || 'сьогодні' }}
        </div>
      </div>
      <div v-if="loading" class="muted">Завантаження...</div>
      <DataTable v-else :columns="columns" :rows="report.results" />
    </div>
  </AppShell>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import AppShell from '@/components/AppShell.vue'
import DataTable from '@/components/DataTable.vue'
import SearchableSelect from '@/components/SearchableSelect.vue'
import { apiRequest } from '@/lib/api'
import { sortFilterOptions, userFilterLabel } from '@/lib/userFilterOptions'
import { useAuthStore } from '@/stores/auth'

type ProfileOption = {
  id: number
  user_detail?: {
    first_name?: string
    last_name?: string
    telegram_username?: string
    email?: string
  }
}

type GroupOption = {
  id: number
  name?: string
  format?: string
}

type EnrollmentOption = {
  group: number
  student: number
  status?: string
  end_date?: string | null
}

type ReportRow = {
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

type ReportResponse = {
  period: { date_from: string | null; date_to: string | null }
  results: ReportRow[]
}

const auth = useAuthStore()
const loading = ref(true)
const error = ref<string | null>(null)
const students = ref<ProfileOption[]>([])
const teachers = ref<ProfileOption[]>([])
const groups = ref<GroupOption[]>([])
const enrollments = ref<EnrollmentOption[]>([])
const filters = reactive({ date_from: '', date_to: '', student: '', teacher: '', group: '' })
const report = ref<ReportResponse>({
  period: { date_from: null, date_to: null },
  results: [],
})

const canChooseStudent = computed(() => auth.me?.role !== 'student')
const reportStudents = computed(() => {
  if (auth.me?.role !== 'teacher') return students.value
  const teacherStudentIds = new Set(
    enrollments.value
      .filter((enrollment) => enrollment.status === 'active' && !enrollment.end_date)
      .map((enrollment) => enrollment.student),
  )
  return students.value.filter((student) => teacherStudentIds.has(student.id))
})
const studentFilterOptions = computed(() => [
  { value: '', label: 'Оберіть учня' },
  ...sortFilterOptions(
    reportStudents.value.map((student) => ({
      value: String(student.id),
      label: userFilterLabel(student, 'Учень'),
    })),
  ),
])
const teacherFilterOptions = computed(() => [
  { value: '', label: 'Всі викладачі' },
  ...sortFilterOptions(
    teachers.value.map((teacher) => ({
      value: String(teacher.id),
      label: userFilterLabel(teacher, 'Викладач'),
    })),
  ),
])
const groupFilterOptions = computed(() => [
  { value: '', label: 'Всі групи' },
  ...groups.value
    .filter((group) => group.format === 'group')
    .filter(
      (group) =>
        !filters.student ||
        enrollments.value.some(
          (enrollment) =>
            enrollment.group === group.id && enrollment.student === Number(filters.student),
        ),
    )
    .sort((left, right) => groupLabel(left).localeCompare(groupLabel(right), 'uk'))
    .map((group) => ({ value: String(group.id), label: groupLabel(group) })),
])

watch(
  () => filters.student,
  () => {
    if (
      filters.group &&
      !groupFilterOptions.value.some((option) => option.value === filters.group)
    ) {
      filters.group = ''
    }
  },
)

const columns = [
  { key: 'group_name', label: 'Група' },
  { key: 'teacher_name', label: 'Викладач' },
  {
    key: 'attended_lessons',
    label: 'Учень був присутній',
    render: (row: ReportRow) => (row.attended_lessons == null ? '—' : String(row.attended_lessons)),
  },
  {
    key: 'first_attended_date',
    label: 'Перше відвідане заняття',
    render: (row: ReportRow) => formatReportDate(row.first_attended_date),
  },
  {
    key: 'last_attended_date',
    label: 'Останнє відвідане заняття',
    render: (row: ReportRow) => formatReportDate(row.last_attended_date),
  },
  { key: 'total_lessons', label: 'Всього завершених занять' },
]

function formatReportDate(value: string | null) {
  if (!value) return '—'
  const [year, month, day] = value.split('-')
  return year && month && day ? `${day}.${month}.${year}` : value
}

function groupLabel(group: GroupOption) {
  return group.name || `Група #${group.id}`
}

function reportPath() {
  const params = new URLSearchParams()
  if (filters.date_from) params.set('date_from', filters.date_from)
  if (filters.date_to) params.set('date_to', filters.date_to)
  if (filters.student) params.set('student', filters.student)
  if (filters.teacher) params.set('teacher', filters.teacher)
  if (filters.group) params.set('group', filters.group)
  const query = params.toString()
  return `/api/my/reports/${query ? `?${query}` : ''}`
}

async function loadLookups() {
  const [studentRows, teacherRows, groupRows, enrollmentRows] = await Promise.all([
    apiRequest<ProfileOption[]>('/api/users/students/'),
    apiRequest<ProfileOption[]>('/api/users/teachers/'),
    apiRequest<GroupOption[]>('/api/academics/groups/'),
    apiRequest<EnrollmentOption[]>('/api/academics/enrollments/'),
  ])
  students.value = studentRows
  teachers.value = teacherRows
  groups.value = groupRows
  enrollments.value = enrollmentRows
}

async function loadReport() {
  loading.value = true
  error.value = null
  try {
    report.value = await apiRequest<ReportResponse>(reportPath())
  } catch (e: any) {
    error.value = e?.payload?.detail || e?.message || 'Не вдалося завантажити звіт'
  } finally {
    loading.value = false
  }
}

async function loadPage() {
  loading.value = true
  error.value = null
  try {
    await Promise.all([loadLookups(), loadReport()])
  } catch (e: any) {
    error.value = e?.payload?.detail || e?.message || 'Не вдалося завантажити довідники'
  } finally {
    loading.value = false
  }
}

function clearFilters() {
  filters.date_from = ''
  filters.date_to = ''
  filters.student = ''
  filters.teacher = ''
  filters.group = ''
  void loadReport()
}

onMounted(async () => {
  await auth.bootstrap()
  await auth.refreshMe()
  await loadPage()
})
</script>

<style scoped>
.filters-panel {
  margin-bottom: 12px;
}

.filters {
  display: grid;
  grid-template-columns: repeat(5, minmax(130px, 1fr)) auto auto;
  gap: 10px;
  align-items: end;
}

.report-header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.report-period {
  color: var(--muted);
  font-size: 13px;
}

.field-hint {
  margin-top: 8px;
  color: var(--muted);
  font-size: 13px;
}

@media (max-width: 1100px) {
  .filters {
    grid-template-columns: repeat(3, minmax(150px, 1fr));
  }
}

@media (max-width: 720px) {
  .filters {
    grid-template-columns: 1fr;
  }

  .report-header {
    display: grid;
    gap: 4px;
  }
}
</style>
