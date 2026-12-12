<template>
  <ion-page>
    <MobileHeader
      title="Групи"
      :refresh="load"
      :loading="loading"
      :action="canManage ? openCreate : undefined"
      action-label="Створити групу"
    />
    <ion-content :fullscreen="true">
      <div class="page-intro page-intro--compact">
        <p class="eyebrow">Навчання</p>
        <h1>Мої групи</h1>
        <p>Склад і прогрес навчальних груп.</p>
      </div>
      <div class="page-body">
        <p v-if="notice" class="action-notice">{{ notice }}</p>

        <section v-if="canManage" class="filter-panel" aria-label="Фільтри груп">
          <div class="filter-panel__header">
            <h2>Фільтри</h2>
            <ion-button fill="clear" size="small" :disabled="!hasGroupFilters" @click="clearGroupFilters">
              Очистити
            </ion-button>
          </div>
          <div class="filter-grid">
            <MobileSearchableSelect
              v-model="groupFilters.group"
              label="Група"
              :options="groupFilterOptions"
              @change="normalizeGroupFilters"
            />
            <MobileSearchableSelect
              v-if="isAdmin"
              v-model="groupFilters.teacher"
              label="Викладач"
              :options="teacherFilterOptions"
              @change="normalizeGroupFilters"
            />
            <MobileSearchableSelect
              v-model="groupFilters.student"
              label="Учень"
              :options="studentFilterOptions"
              @change="normalizeGroupFilters"
            />
          </div>
        </section>

        <PageState
          :loading="loading"
          :error="error"
          :empty="filteredGroups.length === 0"
          :retry="load"
          :empty-text="hasGroupFilters ? 'За вибраними фільтрами груп немає' : 'Активних груп немає'"
        >
          <div class="item-list">
            <article v-for="group in filteredGroups" :key="group.id" class="data-item data-item--stacked">
              <div class="data-item__topline">
                <div>
                  <h2>{{ group.name || `Група #${group.id}` }}</h2>
                  <span class="format-badge">{{ group.format === 'individual' ? 'Індивідуальна' : 'Групова' }}</span>
                  <span
                    v-if="isAdmin"
                    class="status-badge"
                    :data-status="group.is_active === false ? 'inactive' : 'active'"
                  >
                    {{ group.is_active === false ? 'Неактивна' : 'Активна' }}
                  </span>
                </div>
                <ion-button
                  v-if="isAdmin"
                  class="icon-action"
                  fill="clear"
                  size="small"
                  :aria-label="`Редагувати ${group.name || `групу ${group.id}`}`"
                  @click="openEdit(group)"
                >
                  <ion-icon slot="icon-only" :icon="createOutline" />
                </ion-button>
              </div>
              <div class="metric-row">
                <div><strong>{{ group.completed_lessons_count ?? 0 }}</strong><span>проведено</span></div>
                <div><strong>{{ group.lessons_until_next_billing ?? '—' }}</strong><span>до оплати</span></div>
                <div v-if="canSeeTeacherRate"><strong>{{ formatMoney(group.teacher_rate ?? undefined) }}</strong><span>Оплата викладача</span></div>
              </div>
            </article>
          </div>
        </PageState>
      </div>
    </ion-content>

    <ion-modal :is-open="editorOpen" @didDismiss="closeEditor">
      <ion-header class="ion-no-border">
        <ion-toolbar>
          <ion-buttons slot="start">
            <ion-button :disabled="saving || savingAttendanceRates || savingPricing" @click="closeEditor">Скасувати</ion-button>
          </ion-buttons>
          <ion-title>{{ editingId ? 'Редагувати групу' : 'Нова група' }}</ion-title>
          <ion-buttons slot="end">
            <ion-button strong :disabled="saving || savingAttendanceRates || savingPricing" @click="saveGroup">Зберегти</ion-button>
          </ion-buttons>
        </ion-toolbar>
      </ion-header>
      <ion-content>
        <form class="mobile-form" @submit.prevent="saveGroup">
          <p v-if="formError" class="form-error form-error--panel">{{ formError }}</p>

          <MobileSearchableSelect
            v-model="subjectModel"
            label="Предмет"
            :options="subjectOptions"
          />

          <MobileSearchableSelect
            v-if="isAdmin"
            v-model="teacherModel"
            label="Викладач"
            :options="teacherOptions"
          />

          <label class="mobile-field">
            <span>Формат</span>
            <select v-model="form.format" class="mobile-control">
              <option value="group">Групова</option>
              <option value="individual">Індивідуальна</option>
            </select>
          </label>

          <div v-if="isAdmin" class="mobile-form-grid">
            <label class="mobile-field">
              <span>Ціна для учня</span>
              <input v-model="form.student_price" class="mobile-control" type="number" min="0" step="0.01" required />
            </label>
          </div>

          <fieldset v-if="isAdmin && editingId" class="choice-list pricing-section">
            <legend>Зміна вартості уроку</legend>

            <div v-if="loadingPricingRules" class="attendance-rate-loading">
              <ion-spinner name="crescent" />
              <span>Завантаження тарифів...</span>
            </div>

            <template v-else>
              <label class="mobile-field">
                <span>Дата початку дії</span>
                <input
                  v-model="pricingForm.effective_from_date"
                  class="mobile-control"
                  type="date"
                  @change="hydratePricingFormFromRules"
                />
              </label>

              <div class="pricing-grid">
                <label class="mobile-field">
                  <span>Ціна для учня</span>
                  <input
                    v-model="pricingForm.student_price"
                    class="mobile-control"
                    type="number"
                    min="0"
                    step="0.01"
                    inputmode="decimal"
                    placeholder="0.00"
                  />
                </label>
                <label class="mobile-field">
                  <span>Оплата викладача</span>
                  <input
                    v-model="pricingForm.teacher_rate"
                    class="mobile-control"
                    type="number"
                    min="0"
                    step="0.01"
                    inputmode="decimal"
                    placeholder="0.00"
                  />
                </label>
              </div>

              <ion-button
                class="attendance-rate-submit"
                expand="block"
                fill="outline"
                type="button"
                :disabled="savingPricing || !pricingForm.effective_from_date"
                @click="savePricingRule"
              >
                <ion-spinner v-if="savingPricing" name="crescent" />
                <span v-else>Зберегти вартість</span>
              </ion-button>

              <div v-if="selectedGroupPricingRules.length" class="pricing-rules-list">
                <span class="field-hint">Історія вартості</span>
                <div v-for="rule in selectedGroupPricingRules" :key="rule.id" class="pricing-rule-row">
                  <span>{{ dateInputValue(rule.effective_from) }}</span>
                  <span>{{ formatMoney(rule.student_price) }} / {{ formatMoney(rule.teacher_rate) }}</span>
                </div>
              </div>
            </template>
          </fieldset>

          <fieldset v-if="isAdmin && editingId && form.format === 'group'" class="choice-list attendance-rate-section">
            <legend>Виплата викладачу за присутніми</legend>

            <div v-if="loadingAttendanceRates" class="attendance-rate-loading">
              <ion-spinner name="crescent" />
              <span>Завантаження ставок...</span>
            </div>

            <template v-else>
              <label class="mobile-field">
                <span>Дата початку дії</span>
                <input
                  v-model="attendanceRateForm.effective_from_date"
                  class="mobile-control"
                  type="date"
                  @change="hydrateAttendanceRateFormFromRules"
                />
              </label>

              <div class="attendance-rate-grid">
                <label v-for="tier in attendanceRateTiers" :key="tier.present_count" class="mobile-field">
                  <span>{{ tier.label }}</span>
                  <input
                    v-model="attendanceRateForm.rates[tier.present_count]"
                    class="mobile-control"
                    type="number"
                    min="0"
                    step="0.01"
                    inputmode="decimal"
                    placeholder="0.00"
                  />
                </label>
              </div>

              <ion-button
                class="attendance-rate-submit"
                expand="block"
                fill="outline"
                type="button"
                :disabled="savingAttendanceRates || !attendanceRateForm.effective_from_date"
                @click="saveAttendanceRateGrid"
              >
                <ion-spinner v-if="savingAttendanceRates" name="crescent" />
                <span v-else>Зберегти ставки</span>
              </ion-button>
            </template>
          </fieldset>

          <fieldset class="choice-list">
            <legend>Учні групи</legend>
            <div class="selected-student-summary">
              <span>Обрано учнів: {{ form.students.length }}</span>
              <div v-if="selectedStudentLabels.length" class="selected-student-list">
                <span v-for="(studentLabel, index) in selectedStudentLabels" :key="`${studentLabel}-${index}`">{{ studentLabel }}</span>
              </div>
            </div>
            <p v-if="students.length === 0" class="field-hint">Доступних учнів немає</p>
            <label v-else class="mobile-field student-search-field">
              <span>Пошук учня</span>
              <input
                v-model="studentQuery"
                class="mobile-control"
                type="search"
                placeholder="Введіть ім’я..."
                autocomplete="off"
              />
            </label>
            <p v-if="students.length > 0 && filteredStudents.length === 0" class="field-hint">Нічого не знайдено</p>
            <label v-for="student in filteredStudents" :key="student.id" class="choice-row">
              <span>{{ profileLabel(student, 'Учень') }}</span>
              <ion-checkbox
                :checked="form.students.includes(student.id)"
                :aria-label="profileLabel(student, 'Учень')"
                @ion-change="toggleStudent(student.id, $event.detail.checked)"
              />
            </label>
          </fieldset>

          <label class="choice-row choice-row--standalone">
            <span>Активна група</span>
            <ion-toggle v-model="form.is_active" aria-label="Активна група" />
          </label>

          <ion-button class="mobile-submit" expand="block" type="submit" :disabled="saving || savingAttendanceRates || savingPricing">
            <ion-spinner v-if="saving" name="crescent" />
            <span v-else>Зберегти групу</span>
          </ion-button>
        </form>
      </ion-content>
    </ion-modal>
  </ion-page>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  IonButton,
  IonButtons,
  IonCheckbox,
  IonContent,
  IonHeader,
  IonIcon,
  IonModal,
  IonPage,
  IonSpinner,
  IonTitle,
  IonToggle,
  IonToolbar,
} from '@ionic/vue'
import { createOutline } from 'ionicons/icons'
import MobileHeader from '@/components/MobileHeader.vue'
import MobileSearchableSelect from '@/components/MobileSearchableSelect.vue'
import PageState from '@/components/PageState.vue'
import { ApiError, apiRequest, errorMessage } from '@/services/api'
import { usePageData } from '@/composables/usePageData'
import { useAuthStore } from '@/stores/auth'
import type { Enrollment, GroupAttendanceRate, GroupPricing, ProfileOption, StudyGroup, Subject } from '@/types/api'
import { formatMoney } from '@/utils/format'
import { sortFilterOptions, userFilterOptions } from '@/utils/userFilterOptions'

const auth = useAuthStore()
const groups = ref<StudyGroup[]>([])
const subjects = ref<Subject[]>([])
const students = ref<ProfileOption[]>([])
const teachers = ref<ProfileOption[]>([])
const enrollments = ref<Enrollment[]>([])
const editorOpen = ref(false)
const editingId = ref<number | null>(null)
const saving = ref(false)
const loadingAttendanceRates = ref(false)
const savingAttendanceRates = ref(false)
const loadingPricingRules = ref(false)
const savingPricing = ref(false)
const formError = ref('')
const notice = ref('')
const { loading, error, run } = usePageData()

const isAdmin = computed(() => Boolean(auth.me?.is_staff || auth.me?.role === 'admin'))
const canManage = computed(() => isAdmin.value || auth.me?.role === 'teacher')
const canSeeTeacherRate = computed(() => isAdmin.value || auth.me?.role === 'teacher')

const groupFilters = reactive({ group: '', teacher: '', student: '' })
const hasGroupFilters = computed(() => Boolean(groupFilters.group || groupFilters.teacher || groupFilters.student))
const groupFilterOptions = computed(() => [
  { value: '', label: 'Усі групи' },
  ...sortFilterOptions(groups.value.filter((group) => (
    (!groupFilters.teacher || String(group.teacher ?? '') === groupFilters.teacher)
    && (!groupFilters.student || groupHasActiveStudent(group.id, groupFilters.student))
  )).map((group) => ({
    value: String(group.id),
    label: group.name || `Група #${group.id}`,
  }))),
])
const teacherFilterOptions = computed(() => userFilterOptions(
  teachers.value.filter((teacher) => (
    groups.value.some((group) => (
      (!groupFilters.group || String(group.id) === groupFilters.group)
      && String(group.teacher ?? '') === String(teacher.id)
      && (!groupFilters.student || groupHasActiveStudent(group.id, groupFilters.student))
    ))
  )),
  'Усі викладачі',
  'Викладач',
))
const studentFilterOptions = computed(() => userFilterOptions(
  students.value.filter((student) => (
    (!groupFilters.teacher && !groupFilters.group)
    || groups.value.some((group) => (
      (!groupFilters.group || String(group.id) === groupFilters.group)
      && (!groupFilters.teacher || String(group.teacher ?? '') === String(groupFilters.teacher))
      && groupHasActiveStudent(group.id, String(student.id))
    ))
  )),
  'Усі учні',
  'Учень',
))
const subjectOptions = computed(() => [
  { value: '', label: 'Оберіть предмет' },
  ...sortFilterOptions(subjects.value.map((subject) => ({ value: String(subject.id), label: subject.name }))),
])
const teacherOptions = computed(() => [
  { value: '', label: 'Оберіть викладача' },
  ...sortFilterOptions(teachers.value.map((teacher) => ({ value: String(teacher.id), label: profileLabel(teacher, 'Викладач') }))),
])
const subjectModel = computed({
  get: () => form.subject == null ? '' : String(form.subject),
  set: (value: string) => { form.subject = value ? Number(value) : null },
})
const teacherModel = computed({
  get: () => form.teacher == null ? '' : String(form.teacher),
  set: (value: string) => { form.teacher = value ? Number(value) : null },
})
const studentQuery = ref('')
const sortedStudents = computed(() => sortFilterOptions(
  students.value.map((student) => ({ student, label: profileLabel(student, 'Учень') })),
))
const filteredStudents = computed(() => {
  const query = studentQuery.value.trim().toLocaleLowerCase('uk-UA')
  const options = query
    ? sortedStudents.value.filter((option) => option.label.toLocaleLowerCase('uk-UA').includes(query))
    : sortedStudents.value
  return options.map((option) => option.student)
})
const filteredGroups = computed(() => groups.value.filter((group) => {
  if (auth.me?.role === 'teacher' && group.is_active === false) return false
  if (groupFilters.group && String(group.id) !== groupFilters.group) return false
  if (groupFilters.teacher && String(group.teacher ?? '') !== groupFilters.teacher) return false
  if (groupFilters.student) {
    if (!groupHasActiveStudent(group.id, groupFilters.student)) return false
  }
  return true
}))

const form = reactive({
  subject: null as number | null,
  teacher: null as number | null,
  format: 'group',
  student_price: '0.00',
  students: [] as number[],
  is_active: true,
})

const selectedStudentLabels = computed(() => form.students.map((studentId) => {
  const student = students.value.find((item) => item.id === studentId)
  return student ? profileLabel(student, 'Учень') : `Учень #${studentId}`
}))

const attendanceRateTiers = [
  { present_count: 1, label: '1 учень' },
  { present_count: 2, label: '2 учні' },
  { present_count: 3, label: '3 учні' },
  { present_count: 4, label: '4+ учні' },
]
const attendanceRateRules = ref<GroupAttendanceRate[]>([])
const attendanceRateForm = reactive({
  effective_from_date: '',
  rates: emptyAttendanceRateRates(),
})
const selectedGroupAttendanceRateRules = computed(() => {
  if (!editingId.value) return []
  return attendanceRateRules.value
    .filter((rule) => Number(rule.group) === Number(editingId.value))
    .sort((a, b) => (
      a.present_count - b.present_count
      || new Date(b.effective_from).getTime() - new Date(a.effective_from).getTime()
      || b.id - a.id
    ))
})
const pricingRules = ref<GroupPricing[]>([])
const pricingForm = reactive({
  effective_from_date: '',
  student_price: '',
  teacher_rate: '',
})
const selectedGroupPricingRules = computed(() => {
  if (!editingId.value) return []
  return pricingRules.value
    .filter((rule) => Number(rule.group) === Number(editingId.value))
    .sort((a, b) => (
      new Date(b.effective_from).getTime() - new Date(a.effective_from).getTime()
      || b.id - a.id
    ))
})

function clearGroupFilters() {
  Object.assign(groupFilters, { group: '', teacher: '', student: '' })
}

function groupHasActiveStudent(groupId: number, studentId: string) {
  return enrollments.value.some((item) => (
    Number(item.group) === Number(groupId)
    && item.status === 'active'
    && String(item.student) === studentId
  ))
}

function normalizeGroupFilters() {
  const groupIds = new Set(
    groupFilterOptions.value.map((option) => option.value).filter(Boolean),
  )
  if (groupFilters.group && !groupIds.has(groupFilters.group)) {
    groupFilters.group = ''
  }

  const teacherIds = new Set(
    teacherFilterOptions.value.map((option) => option.value).filter(Boolean),
  )
  if (groupFilters.teacher && !teacherIds.has(groupFilters.teacher)) {
    groupFilters.teacher = ''
  }

  const studentIds = new Set(
    studentFilterOptions.value.map((option) => option.value).filter(Boolean),
  )
  if (groupFilters.student && !studentIds.has(groupFilters.student)) {
    groupFilters.student = ''
  }
}

function profileLabel(profile: ProfileOption, fallback: string) {
  const user = profile.user_detail
  if (!user) return `${fallback} #${profile.id}`
  return [user.first_name, user.last_name].filter(Boolean).join(' ')
    || user.telegram_username
    || user.email
    || `${fallback} #${profile.id}`
}

function todayDate() {
  const date = new Date()
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

function dateInputValue(value?: string | null) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (part: number) => String(part).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

function emptyAttendanceRateRates() {
  return Object.fromEntries(attendanceRateTiers.map((tier) => [tier.present_count, ''])) as Record<number, string>
}

function resetAttendanceRateForm() {
  attendanceRateForm.effective_from_date = todayDate()
  attendanceRateForm.rates = emptyAttendanceRateRates()
  attendanceRateRules.value = []
}

function resetPricingForm() {
  pricingForm.effective_from_date = todayDate()
  pricingForm.student_price = ''
  pricingForm.teacher_rate = ''
  pricingRules.value = []
}

function currentAttendanceRateRule(presentCount: number, date: string) {
  return selectedGroupAttendanceRateRules.value
    .filter((rule) => Number(rule.present_count) <= presentCount && dateInputValue(rule.effective_from) <= date)
    .sort((a, b) => {
      const byPresentCount = Number(b.present_count) - Number(a.present_count)
      if (byPresentCount !== 0) return byPresentCount
      const byDate = dateInputValue(b.effective_from).localeCompare(dateInputValue(a.effective_from))
      if (byDate !== 0) return byDate
      return b.id - a.id
    })[0]
}

function hydrateAttendanceRateFormFromRules() {
  const date = attendanceRateForm.effective_from_date
  const rates = emptyAttendanceRateRates()
  if (!editingId.value || !date) {
    attendanceRateForm.rates = rates
    return
  }

  for (const tier of attendanceRateTiers) {
    const rule = currentAttendanceRateRule(tier.present_count, date)
    rates[tier.present_count] = rule ? String(rule.teacher_rate) : ''
  }
  attendanceRateForm.rates = rates
}

async function loadAttendanceRateRules(groupId: number) {
  const rules = await apiRequest<GroupAttendanceRate[]>(`/api/academics/group-attendance-rates/?group=${groupId}`)
  attendanceRateRules.value = rules
  hydrateAttendanceRateFormFromRules()
}

function hydratePricingFormFromRules() {
  const date = pricingForm.effective_from_date
  const rule = selectedGroupPricingRules.value
    .filter((item) => dateInputValue(item.effective_from) <= date)[0]

  pricingForm.student_price = rule ? String(rule.student_price) : form.student_price
  pricingForm.teacher_rate = rule ? String(rule.teacher_rate) : ''
}

async function loadPricingRules(groupId: number) {
  pricingRules.value = await apiRequest<GroupPricing[]>(`/api/academics/group-pricings/?group=${groupId}`)
  hydratePricingFormFromRules()
}

async function loadLookups() {
  if (!canManage.value) return
  const [subjectRows, studentRows, enrollmentRows, teacherRows] = await Promise.all([
    apiRequest<Subject[]>('/api/academics/subjects/'),
    apiRequest<ProfileOption[]>('/api/users/students/'),
    apiRequest<Enrollment[]>('/api/academics/enrollments/'),
    isAdmin.value ? apiRequest<ProfileOption[]>('/api/users/teachers/') : Promise.resolve([]),
  ])
  subjects.value = subjectRows
  students.value = studentRows
  enrollments.value = enrollmentRows
  teachers.value = teacherRows
}

const load = () => run(async () => {
  groups.value = await apiRequest<StudyGroup[]>('/api/academics/groups/')
  if (canManage.value) await loadLookups()
})

function resetForm() {
  studentQuery.value = ''
  Object.assign(form, {
    subject: subjects.value[0]?.id ?? null,
    teacher: teachers.value[0]?.id ?? null,
    format: 'group',
    student_price: '0.00',
    students: [],
    is_active: true,
  })
  formError.value = ''
}

async function openCreate() {
  try {
    if (!subjects.value.length) await loadLookups()
    editingId.value = null
    resetForm()
    resetAttendanceRateForm()
    resetPricingForm()
    editorOpen.value = true
  } catch (caught) {
    error.value = caught instanceof ApiError ? errorMessage(caught.payload) : 'Не вдалося завантажити дані форми'
  }
}

async function openEdit(group: StudyGroup) {
  if (!isAdmin.value) return

  try {
    if (!subjects.value.length) await loadLookups()
    studentQuery.value = ''
    editingId.value = group.id
    Object.assign(form, {
      subject: group.subject ?? null,
      teacher: group.teacher ?? null,
      format: group.format || 'group',
      student_price: group.student_price ?? '0.00',
      students: enrollments.value
        .filter((item) => item.group === group.id && item.status === 'active')
        .map((item) => item.student),
      is_active: group.is_active ?? true,
    })
    resetAttendanceRateForm()
    resetPricingForm()
    formError.value = ''
    editorOpen.value = true
    if (isAdmin.value) {
      loadingPricingRules.value = true
      try {
        await loadPricingRules(group.id)
      } catch (caught) {
        formError.value = caught instanceof ApiError
          ? errorMessage(caught.payload, 'Не вдалося завантажити тарифи')
          : 'Не вдалося завантажити тарифи'
      } finally {
        loadingPricingRules.value = false
      }
    }
    if (isAdmin.value && form.format === 'group') {
      loadingAttendanceRates.value = true
      try {
        await loadAttendanceRateRules(group.id)
      } catch (caught) {
        formError.value = caught instanceof ApiError
          ? errorMessage(caught.payload, 'Не вдалося завантажити ставки за присутніми')
          : 'Не вдалося завантажити ставки за присутніми'
      } finally {
        loadingAttendanceRates.value = false
      }
    }
  } catch (caught) {
    error.value = caught instanceof ApiError ? errorMessage(caught.payload) : 'Не вдалося завантажити групу'
  }
}

function closeEditor() {
  if (saving.value || savingAttendanceRates.value || savingPricing.value) return
  editorOpen.value = false
  editingId.value = null
  resetAttendanceRateForm()
  resetPricingForm()
  formError.value = ''
}

function toggleStudent(studentId: number, checked: boolean) {
  form.students = checked
    ? Array.from(new Set([...form.students, studentId]))
    : form.students.filter((id) => id !== studentId)
}

async function saveGroup() {
  if (!form.subject || (isAdmin.value && !form.teacher)) {
    formError.value = 'Заповніть предмет і викладача.'
    return
  }

  saving.value = true
  formError.value = ''
  try {
    const body: Record<string, unknown> = {
      subject: form.subject,
      format: form.format,
      is_active: form.is_active,
    }
    if (isAdmin.value) {
      body.teacher = form.teacher
      body.student_price = form.student_price
    }

    const group = editingId.value
      ? await apiRequest<StudyGroup>(`/api/academics/groups/${editingId.value}/`, { method: 'PATCH', body })
      : await apiRequest<StudyGroup>('/api/academics/groups/', { method: 'POST', body })

    await apiRequest(`/api/academics/groups/${group.id}/students/`, {
      method: 'POST',
      body: { student_ids: form.students },
    })
    notice.value = editingId.value ? 'Групу оновлено.' : 'Групу створено.'
    editorOpen.value = false
    editingId.value = null
    await load()
  } catch (caught) {
    formError.value = caught instanceof ApiError
      ? errorMessage(caught.payload, 'Не вдалося зберегти групу')
      : 'Не вдалося зберегти групу'
  } finally {
    saving.value = false
  }
}

async function savePricingRule() {
  if (!editingId.value || !pricingForm.effective_from_date) return

  const studentPrice = Number(String(pricingForm.student_price).replace(',', '.'))
  const teacherRate = Number(String(pricingForm.teacher_rate).replace(',', '.'))
  if (!Number.isFinite(studentPrice) || studentPrice < 0 || !Number.isFinite(teacherRate) || teacherRate < 0) {
    formError.value = 'Вкажіть коректні ціни для учня та викладача.'
    return
  }

  savingPricing.value = true
  formError.value = ''
  try {
    const groupId = editingId.value
    const formDate = pricingForm.effective_from_date
    const effectiveFrom = new Date(`${formDate}T00:00:00`).toISOString()
    const matchingRules = selectedGroupPricingRules.value
      .filter((rule) => dateInputValue(rule.effective_from) === formDate)
      .sort((a, b) => b.id - a.id)
    const keep = matchingRules[0]
    const body = {
      group: groupId,
      student_price: studentPrice.toFixed(2),
      teacher_rate: teacherRate.toFixed(2),
      effective_from: effectiveFrom,
    }

    if (keep) {
      await apiRequest<GroupPricing>(`/api/academics/group-pricings/${keep.id}/`, {
        method: 'PATCH',
        body,
      })
    } else {
      await apiRequest<GroupPricing>('/api/academics/group-pricings/', {
        method: 'POST',
        body,
      })
    }

    for (const duplicate of matchingRules.slice(1)) {
      await apiRequest(`/api/academics/group-pricings/${duplicate.id}/`, { method: 'DELETE' })
    }

    await loadPricingRules(groupId)
    notice.value = 'Вартість уроків збережено.'
  } catch (caught) {
    formError.value = caught instanceof ApiError
      ? errorMessage(caught.payload, 'Не вдалося зберегти вартість уроків')
      : 'Не вдалося зберегти вартість уроків'
  } finally {
    savingPricing.value = false
  }
}

async function saveAttendanceRateGrid() {
  if (!editingId.value || !attendanceRateForm.effective_from_date) return

  const parsedRates = attendanceRateTiers.map((tier) => {
    const raw = attendanceRateForm.rates[tier.present_count] ?? ''
    const rate = Number(String(raw).replace(',', '.'))
    return { ...tier, raw, rate }
  })
  if (parsedRates.some((item) => item.raw === '' || !Number.isFinite(item.rate) || item.rate < 0)) {
    formError.value = 'Заповніть ставки для 1, 2, 3 та 4+ учнів.'
    return
  }

  savingAttendanceRates.value = true
  formError.value = ''
  try {
    const groupId = editingId.value
    const formDate = attendanceRateForm.effective_from_date
    const effectiveFrom = new Date(`${formDate}T00:00:00`).toISOString()

    for (const item of parsedRates) {
      const matchingRules = selectedGroupAttendanceRateRules.value
        .filter((rule) => Number(rule.present_count) === item.present_count && dateInputValue(rule.effective_from) === formDate)
        .sort((a, b) => b.id - a.id)
      const keep = matchingRules[0]

      if (keep) {
        await apiRequest<GroupAttendanceRate>(`/api/academics/group-attendance-rates/${keep.id}/`, {
          method: 'PATCH',
          body: {
            teacher_rate: item.rate.toFixed(2),
            effective_from: effectiveFrom,
          },
        })
      } else {
        await apiRequest<GroupAttendanceRate>('/api/academics/group-attendance-rates/', {
          method: 'POST',
          body: {
            group: groupId,
            present_count: item.present_count,
            teacher_rate: item.rate.toFixed(2),
            effective_from: effectiveFrom,
          },
        })
      }

      for (const duplicate of matchingRules.slice(1)) {
        await apiRequest(`/api/academics/group-attendance-rates/${duplicate.id}/`, { method: 'DELETE' })
      }
    }

    await loadAttendanceRateRules(groupId)
    notice.value = 'Ставки за присутніми збережено.'
  } catch (caught) {
    formError.value = caught instanceof ApiError
      ? errorMessage(caught.payload, 'Не вдалося зберегти ставки за присутніми')
      : 'Не вдалося зберегти ставки за присутніми'
  } finally {
    savingAttendanceRates.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.status-badge {
  display: inline-flex;
  align-items: center;
  margin-top: 5px;
  padding: 3px 8px;
  border-radius: 999px;
  background: rgba(27, 122, 89, 0.12);
  color: #167653;
  font-size: 11px;
  font-weight: 700;
}

.status-badge[data-status='inactive'] {
  background: rgba(176, 84, 56, 0.12);
  color: #a0442d;
}

.attendance-rate-section {
  gap: 14px;
  padding: 14px 12px 12px;
}

.pricing-section {
  gap: 14px;
  padding: 14px 12px 12px;
}

.student-search-field {
  margin: 4px 0 8px;
}

.selected-student-summary {
  display: grid;
  gap: 6px;
  margin: 4px 0 8px;
  color: var(--app-muted);
  font-size: 13px;
}

.selected-student-list {
  display: grid;
  gap: 3px;
  color: var(--app-ink);
}

.attendance-rate-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.pricing-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.pricing-rules-list {
  display: grid;
  gap: 6px;
}

.pricing-rule-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  color: var(--app-ink);
  font-size: 12px;
}

.attendance-rate-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  min-height: 72px;
  color: var(--app-muted);
  font-size: 12px;
}

.attendance-rate-loading ion-spinner {
  width: 20px;
  height: 20px;
}

.attendance-rate-submit {
  --border-radius: 6px;
  margin: 0;
}

@media (max-width: 380px) {
  .attendance-rate-grid,
  .pricing-grid {
    grid-template-columns: 1fr;
  }
}
</style>
