<template>
  <ion-page>
    <MobileHeader title="Звіти" :refresh="load" :loading="loading" />
    <ion-content :fullscreen="true">
      <div class="page-intro page-intro--compact">
        <p class="eyebrow">Моє</p>
        <h1>Звіти</h1>
        <p>Кількість завершених занять у групах.</p>
      </div>

      <div class="page-body">
        <section class="filter-panel" aria-label="Фільтри звіту">
          <div class="filter-panel__header">
            <h2>Кількість занять в групі</h2>
            <ion-button
              fill="clear"
              size="small"
              :disabled="!hasFilters || loading"
              @click="clearFilters"
            >
              Очистити
            </ion-button>
          </div>

          <form class="filter-grid report-filter-grid" @submit.prevent="applyFilters">
            <label class="mobile-field">
              <span>З</span>
              <input v-model="filters.date_from" class="mobile-control" type="date" />
            </label>
            <label class="mobile-field">
              <span>До</span>
              <input v-model="filters.date_to" class="mobile-control" type="date" />
            </label>
            <MobileSearchableSelect
              v-if="canChooseStudent"
              v-model="filters.student"
              label="Учень"
              :options="studentFilterOptions"
            />
            <MobileSearchableSelect
              v-model="filters.teacher"
              label="Викладач"
              :options="teacherFilterOptions"
            />
            <MobileSearchableSelect
              v-model="filters.group"
              label="Група"
              :options="groupFilterOptions"
            />
            <ion-button class="filter-submit" type="submit" :disabled="loading">
              Застосувати
            </ion-button>
          </form>
        </section>

        <PageState
          :loading="loading"
          :error="error"
          :empty="report.results.length === 0"
          :retry="load"
          empty-text="За вибраними фільтрами занять немає"
        >
          <div v-if="report.period.date_from || report.period.date_to" class="report-period">
            {{ report.period.date_from || 'початок' }} — {{ report.period.date_to || 'сьогодні' }}
          </div>

          <div class="item-list">
            <article
              v-for="row in report.results"
              :key="`${row.group}-${row.teacher}`"
              class="data-item data-item--stacked"
            >
              <div class="data-item__topline">
                <div>
                  <h2>{{ row.group_name || `Група #${row.group}` }}</h2>
                  <p>{{ row.teacher_name || `Викладач #${row.teacher}` }}</p>
                </div>
              </div>
              <div class="metric-row report-metrics">
                <div>
                  <strong>{{ row.attended_lessons == null ? '—' : row.attended_lessons }}</strong>
                  <span>учень був присутній</span>
                </div>
                <div>
                  <strong>{{ formatReportDate(row.first_attended_date) }}</strong>
                  <span>перше відвідане заняття</span>
                </div>
                <div>
                  <strong>{{ formatReportDate(row.last_attended_date) }}</strong>
                  <span>останнє відвідане заняття</span>
                </div>
                <div>
                  <strong>{{ row.total_lessons }}</strong>
                  <span>завершених занять</span>
                </div>
              </div>
            </article>
          </div>
        </PageState>
      </div>
    </ion-content>
  </ion-page>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { IonButton, IonContent, IonPage } from '@ionic/vue'
import MobileHeader from '@/components/MobileHeader.vue'
import MobileSearchableSelect from '@/components/MobileSearchableSelect.vue'
import PageState from '@/components/PageState.vue'
import { usePageData } from '@/composables/usePageData'
import { apiRequest } from '@/services/api'
import { useAuthStore } from '@/stores/auth'
import type {
  Enrollment,
  GroupLessonsReportResponse,
  ProfileOption,
  StudyGroup,
} from '@/types/api'
import { sortFilterOptions, userFilterLabel, userFilterOptions } from '@/utils/userFilterOptions'

const auth = useAuthStore()
const students = ref<ProfileOption[]>([])
const teachers = ref<ProfileOption[]>([])
const groups = ref<StudyGroup[]>([])
const enrollments = ref<Enrollment[]>([])
const report = ref<GroupLessonsReportResponse>({
  period: { date_from: null, date_to: null },
  results: [],
})
const filters = reactive({ date_from: '', date_to: '', student: '', teacher: '', group: '' })
const { loading, error, run } = usePageData()

const canChooseStudent = computed(() => auth.me?.role !== 'student')
const hasFilters = computed(() => Object.values(filters).some(Boolean))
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
  ...sortFilterOptions(reportStudents.value.map((student) => ({
    value: String(student.id),
    label: userFilterLabel(student, 'Учень'),
  }))),
])
const teacherFilterOptions = computed(() => userFilterOptions(teachers.value, 'Усі викладачі', 'Викладач'))
const groupFilterOptions = computed(() => [
  { value: '', label: 'Всі групи' },
  ...groups.value
    .filter((group) => group.format === 'group')
    .filter((group) => (
      !filters.student
      || enrollments.value.some((enrollment) => (
        Number(enrollment.group) === Number(group.id)
        && Number(enrollment.student) === Number(filters.student)
      ))
    ))
    .sort((left, right) => groupLabel(left).localeCompare(groupLabel(right), 'uk-UA'))
    .map((group) => ({ value: String(group.id), label: groupLabel(group) })),
])

watch(
  () => filters.student,
  () => {
    if (filters.group && !groupFilterOptions.value.some((option) => option.value === filters.group)) {
      filters.group = ''
    }
  },
)

function groupLabel(group: StudyGroup) {
  return group.name || `Група #${group.id}`
}

function formatReportDate(value: string | null) {
  if (!value) return '—'
  const [year, month, day] = value.split('-')
  return year && month && day ? `${day}.${month}.${year}` : value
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
    canChooseStudent.value
      ? apiRequest<ProfileOption[]>('/api/users/students/')
      : Promise.resolve([]),
    apiRequest<ProfileOption[]>('/api/users/teachers/'),
    apiRequest<StudyGroup[]>('/api/academics/groups/'),
    apiRequest<Enrollment[]>('/api/academics/enrollments/'),
  ])
  students.value = studentRows
  teachers.value = teacherRows
  groups.value = groupRows
  enrollments.value = enrollmentRows
}

async function fetchReport() {
  report.value = await apiRequest<GroupLessonsReportResponse>(reportPath())
}

const load = () => run(async () => {
  await Promise.all([loadLookups(), fetchReport()])
})

const applyFilters = () => run(fetchReport)

function clearFilters() {
  Object.assign(filters, { date_from: '', date_to: '', student: '', teacher: '', group: '' })
  void applyFilters()
}

onMounted(load)
</script>

<style scoped>
.report-filter-grid {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.report-period {
  margin-bottom: 12px;
  color: var(--app-muted);
  font-size: 12px;
}

.report-metrics {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.report-metrics span {
  line-height: 1.25;
}

@media (max-width: 360px) {
  .report-filter-grid {
    grid-template-columns: 1fr;
  }
}
</style>
