import {
  Activity,
  BarChart3,
  CalendarCheck2,
  CheckCircle2,
  Lock,
  LogOut,
  Pill,
  ShieldCheck,
  Stethoscope,
  UserCheck,
} from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'

import { Feedback } from '@/components/shared/feedback'
import { PageHeader } from '@/components/shared/page-header'
import { IconTile, Panel, PanelHeading } from '@/components/shared/panel'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { DemoApiError } from '@/features/demo/api-client'
import { formatSlot } from '@/features/doctor-discovery/slot-format'
import type {
  AdminOverview,
  AnalyticsReport,
  AuthUser,
  CoreDoctorMatch,
  DoctorWorkspace,
  PatientTimeline,
} from '@/features/portal/models'
import {
  confirmDoctorPrescription,
  createDoctorConsultation,
  fetchAdminOverview,
  fetchAnalyticsReport,
  fetchCurrentUser,
  fetchDoctorWorkspace,
  fetchPatientTimeline,
  fetchVerifiedDoctors,
  finalizeDoctorConsultation,
  grantDoctorAccess,
  issueDoctorPrescription,
  loadStoredToken,
  logPatientDose,
  loginAccount,
  registerPatientAccount,
  reserveCoreSlot,
  revokeDoctorAccess,
  saveStoredToken,
  setDoctorVerified,
  submitPatientObservation,
} from '@/features/portal/portal-api'

const DEMO_ACCOUNTS = [
  { label: 'Patient · Alex Taylor', email: 'alex@aurore.local' },
  { label: 'Doctor · Dr. Mina Rayhan', email: 'mina@aurore.local' },
  { label: 'Admin · System Governance', email: 'admin@aurore.local' },
] as const

const DEMO_PASSWORD_VALUE = 'AuroreDemo2026!'

export function PortalPage() {
  const [token, setToken] = useState<string | null>(() => loadStoredToken())
  const [user, setUser] = useState<AuthUser | null>(null)
  const [loadingUser, setLoadingUser] = useState<boolean>(Boolean(token))
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('alex@aurore.local')
  const [password, setPassword] = useState(DEMO_PASSWORD_VALUE)
  const [fullName, setFullName] = useState('')
  const [authError, setAuthError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    if (!token) {
      return
    }
    let active = true
    fetchCurrentUser(token)
      .then((me) => { if (active) setUser(me) })
      .catch(() => {
        if (active) {
          saveStoredToken(null)
          setToken(null)
          setUser(null)
        }
      })
      .finally(() => { if (active) setLoadingUser(false) })
    return () => { active = false }
  }, [token])

  async function handleAuthSubmit(event: FormEvent) {
    event.preventDefault()
    setAuthError('')
    setSubmitting(true)
    try {
      const result = authMode === 'login'
        ? await loginAccount(email, password)
        : await registerPatientAccount({
          email,
          password,
          fullName: fullName.trim() || 'Synthetic Patient',
          preferredLanguage: 'en',
          district: 'Dhaka',
        })
      saveStoredToken(result.accessToken)
      setToken(result.accessToken)
      setUser(result.user)
    } catch (err) {
      setAuthError(err instanceof DemoApiError ? (err.detail ?? err.message) : 'Authentication failed. Check that FastAPI is running.')
    } finally {
      setSubmitting(false)
    }
  }

  async function quickLogin(targetEmail: string) {
    setEmail(targetEmail)
    setPassword(DEMO_PASSWORD_VALUE)
    setAuthError('')
    setSubmitting(true)
    try {
      const result = await loginAccount(targetEmail, DEMO_PASSWORD_VALUE)
      saveStoredToken(result.accessToken)
      setToken(result.accessToken)
      setUser(result.user)
    } catch (err) {
      setAuthError(err instanceof DemoApiError ? (err.detail ?? err.message) : 'Could not sign in. Check that FastAPI and PostgreSQL are seeded.')
    } finally {
      setSubmitting(false)
    }
  }

  function logout() {
    saveStoredToken(null)
    setToken(null)
    setUser(null)
    setLoadingUser(false)
    setAuthError('')
  }

  const isVerifyingSession = Boolean(token) && loadingUser

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Phase 1 · Argon2id + PostgreSQL RLS"
        title="Role Portal & RDBMS Console"
        description="Authenticate with Argon2id + JWT and test least-privilege PostgreSQL Row-Level Security across Patient, Doctor, and Admin roles."
        actions={user && (
          <Button variant="outline" className="h-11 gap-2 px-4" onClick={logout}>
            <LogOut className="size-4" aria-hidden="true" /> Sign out ({user.role})
          </Button>
        )}
      />

      {isVerifyingSession && <Panel><Feedback>Verifying session token…</Feedback></Panel>}

      {!isVerifyingSession && !user && (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1.2fr)_minmax(18rem,1fr)]">
          <Panel className="space-y-5 sm:p-7">
            <div className="flex items-center justify-between gap-3 border-b pb-4">
              <div className="flex items-center gap-2.5">
                <IconTile icon={Lock} />
                <div>
                  <h2 className="text-lg font-semibold tracking-tight">
                    {authMode === 'login' ? 'Sign in to Aurore v0.2' : 'Register synthetic patient'}
                  </h2>
                  <p className="text-xs text-muted-foreground">Argon2id password verification + HS256 JWT + DB RLS</p>
                </div>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setAuthMode(authMode === 'login' ? 'register' : 'login')
                  setAuthError('')
                }}
              >
                {authMode === 'login' ? 'Register new' : 'Back to sign in'}
              </Button>
            </div>

            <form className="space-y-4" onSubmit={(event) => void handleAuthSubmit(event)}>
              {authMode === 'register' && (
                <div className="space-y-1.5">
                  <Label htmlFor="portal-name">Full name (synthetic)</Label>
                  <Input
                    id="portal-name"
                    value={fullName}
                    onChange={(e) => setFullName(e.currentTarget.value)}
                    placeholder="e.g., Tariq Hasan"
                    required
                    className="h-11 bg-card"
                  />
                </div>
              )}
              <div className="space-y-1.5">
                <Label htmlFor="portal-email">Email</Label>
                <Input
                  id="portal-email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.currentTarget.value)}
                  required
                  className="h-11 bg-card"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="portal-password">Password</Label>
                <Input
                  id="portal-password"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.currentTarget.value)}
                  required
                  minLength={8}
                  className="h-11 bg-card"
                />
              </div>
              {authError && <Feedback tone="error">{authError}</Feedback>}
              <Button type="submit" className="h-11 px-5" disabled={submitting}>
                {submitting ? 'Authenticating…' : authMode === 'login' ? 'Sign in' : 'Create patient account'}
              </Button>
            </form>
          </Panel>

          <Panel className="space-y-4">
            <PanelHeading title="Quick synthetic role sign-in" action={<Badge variant="secondary">Demo only</Badge>} />
            <p className="text-sm leading-6 text-muted-foreground">
              Each seeded account connects under its own PostgreSQL role (<code>aurore_patient_db</code>, <code>aurore_doctor_db</code>, <code>aurore_admin_db</code>).
            </p>
            <div className="space-y-2.5">
              {DEMO_ACCOUNTS.map((acct) => (
                <Button
                  key={acct.email}
                  type="button"
                  variant="outline"
                  className="h-12 w-full justify-between bg-card px-4"
                  disabled={submitting}
                  onClick={() => void quickLogin(acct.email)}
                >
                  <span className="font-semibold">{acct.label}</span>
                  <span className="text-xs text-muted-foreground">{acct.email}</span>
                </Button>
              ))}
            </div>
          </Panel>
        </div>
      )}

      {!loadingUser && user && token && (
        <>
          <Panel className="flex flex-wrap items-center justify-between gap-3 border-primary/20 bg-secondary/50">
            <div className="flex items-center gap-3">
              <IconTile icon={ShieldCheck} className="bg-primary text-white" />
              <div>
                <p className="text-base font-semibold">{user.fullName}</p>
                <p className="text-xs text-muted-foreground">
                  {user.email} · DB Role: <code>aurore_{user.role}_db</code>
                </p>
              </div>
            </div>
            <Badge className="h-7 px-3 capitalize">{user.role} workspace</Badge>
          </Panel>

          {user.role === 'patient' && <PatientPortalSection token={token} />}
          {user.role === 'doctor' && <DoctorPortalSection token={token} />}
          {user.role === 'admin' && <AdminPortalSection token={token} />}
        </>
      )}
    </div>
  )
}

function PatientPortalSection({ token }: { token: string }) {
  const [timeline, setTimeline] = useState<PatientTimeline | null>(null)
  const [doctors, setDoctors] = useState<CoreDoctorMatch[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [obsType, setObsType] = useState('Systolic BP (Synthetic)')
  const [obsValue, setObsValue] = useState('120')
  const [obsUnit, setObsUnit] = useState('mmHg')

  async function refreshAll() {
    setLoading(true)
    setError('')
    try {
      const [tl, docs] = await Promise.all([fetchPatientTimeline(token), fetchVerifiedDoctors(token)])
      setTimeline(tl)
      setDoctors(docs)
    } catch (err) {
      setError(err instanceof DemoApiError ? (err.detail ?? err.message) : 'Failed to load patient timeline.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    let active = true
    Promise.all([fetchPatientTimeline(token), fetchVerifiedDoctors(token)])
      .then(([tl, docs]) => {
        if (!active) return
        setTimeline(tl)
        setDoctors(docs)
        setError('')
      })
      .catch((err) => {
        if (!active) return
        setError(err instanceof DemoApiError ? (err.detail ?? err.message) : 'Failed to load patient timeline.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [token])

  async function handleDose(eventId: string, status: 'taken' | 'skipped') {
    setNotice('')
    await logPatientDose(token, eventId, status)
    setNotice(`Recorded dose as ${status}. Adherence recalculated via fn_recorded_adherence.`)
    await refreshAll()
  }

  async function handleObservation(event: FormEvent) {
    event.preventDefault()
    setNotice('')
    const numeric = Number(obsValue)
    if (!Number.isFinite(numeric) || numeric <= 0) return
    await submitPatientObservation(token, { observationType: obsType, reading: numeric, unit: obsUnit })
    setNotice('Observation saved and daily summary updated by statement trigger TR-03.')
    await refreshAll()
  }

  async function handleBook(slotId: string) {
    setNotice('')
    setError('')
    try {
      await reserveCoreSlot(token, slotId)
      setNotice('Slot reserved atomically via CALL pr_reserve_appointment.')
      await refreshAll()
    } catch (err) {
      setError(err instanceof DemoApiError ? (err.detail ?? err.message) : 'Could not reserve slot.')
    }
  }

  async function handleGrant(doctorId: string) {
    await grantDoctorAccess(token, doctorId)
    setNotice('Record access grant created for doctor.')
    await refreshAll()
  }

  async function handleRevoke(grantId: string) {
    await revokeDoctorAccess(token, grantId)
    setNotice('Record access grant revoked immediately.')
    await refreshAll()
  }

  if (loading) return <Panel><Feedback>Loading RLS-protected patient timeline…</Feedback></Panel>

  return (
    <div className="space-y-5">
      {error && <Feedback tone="error">{error}</Feedback>}
      {notice && <div role="status" className="rounded-xl border border-primary/25 bg-secondary px-4 py-3 text-sm font-medium text-secondary-foreground">{notice}</div>}

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel className="space-y-4">
          <PanelHeading
            title="Medication plan (V02)"
            action={
              <Badge variant="secondary">
                Adherence: {timeline?.adherencePct !== null && timeline?.adherencePct !== undefined ? `${timeline.adherencePct}%` : 'N/A'}
              </Badge>
            }
          />
          {!timeline?.dueMedications.length ? (
            <p className="text-sm text-muted-foreground">No active scheduled medications.</p>
          ) : (
            <ul className="space-y-2.5">
              {timeline.dueMedications.slice(0, 6).map((item) => (
                <li key={item.eventId} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-background p-3">
                  <div>
                    <p className="font-semibold text-sm">{item.medicineText}</p>
                    <p className="text-xs text-muted-foreground">
                      {item.doseAmount ?? ''} {item.doseUnit ?? ''} · {item.recurrenceCode} · {formatSlot(item.dueAt)}
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Badge variant={item.eventStatus === 'taken' ? 'default' : 'outline'}>{item.eventStatus}</Badge>
                    {item.eventStatus === 'planned' && (
                      <>
                        <Button size="sm" className="h-8 px-2.5" onClick={() => void handleDose(item.eventId, 'taken')}>Taken</Button>
                        <Button size="sm" variant="outline" className="h-8 px-2.5" onClick={() => void handleDose(item.eventId, 'skipped')}>Skip</Button>
                      </>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel className="space-y-4">
          <PanelHeading title="Health observations & TR-03 daily summary" action={<IconTile icon={Activity} />} />
          <form className="grid gap-2 sm:grid-cols-[1fr_6rem_5.5rem_auto]" onSubmit={(e) => void handleObservation(e)}>
            <Input value={obsType} onChange={(e) => setObsType(e.currentTarget.value)} aria-label="Observation type" className="h-10 bg-card" />
            <Input type="number" step="0.1" value={obsValue} onChange={(e) => setObsValue(e.currentTarget.value)} aria-label="Reading" className="h-10 bg-card" />
            <Input value={obsUnit} onChange={(e) => setObsUnit(e.currentTarget.value)} aria-label="Unit" className="h-10 bg-card" />
            <Button type="submit" className="h-10 px-4">Add</Button>
          </form>
          <div className="space-y-2">
            {timeline?.dailySummaries.map((sum) => (
              <div key={`${sum.observationType}-${sum.summaryDate}`} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-background px-3 py-2 text-xs">
                <span className="font-semibold">{sum.observationType} ({sum.summaryDate})</span>
                <span>Count: {sum.readingCount} · Avg: {sum.avgReading} {sum.unit} (Min {sum.minReading} / Max {sum.maxReading})</span>
              </div>
            ))}
          </div>
        </Panel>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel className="space-y-4">
          <PanelHeading title="Verified doctors (fn_doctor_match_score)" action={<IconTile icon={CalendarCheck2} />} />
          <ul className="space-y-3">
            {doctors.map((doc) => (
              <li key={doc.doctorId} className="space-y-2 rounded-xl border bg-background p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-semibold text-sm">{doc.fullName}</p>
                    <p className="text-xs text-muted-foreground">{doc.specialtyName} · {doc.facilityName} ({doc.district})</p>
                  </div>
                  <Badge variant="secondary">{doc.matchScore} pts</Badge>
                </div>
                <div className="flex flex-wrap gap-2">
                  {doc.openSlots.slice(0, 3).map((slot) => (
                    <Button key={slot.slotId} size="sm" variant="outline" className="h-9 bg-card" onClick={() => void handleBook(slot.slotId)}>
                      Book {formatSlot(slot.startsAt)}
                    </Button>
                  ))}
                  <Button size="sm" variant="ghost" className="h-9 text-xs" onClick={() => void handleGrant(doc.doctorId)}>
                    Share records (30d)
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        </Panel>

        <Panel className="space-y-4">
          <PanelHeading title="Record access grants (RLS)" action={<IconTile icon={UserCheck} />} />
          {!timeline?.grants.length ? (
            <p className="text-sm text-muted-foreground">No doctor sharing grants created yet.</p>
          ) : (
            <ul className="space-y-2.5">
              {timeline.grants.map((grant) => (
                <li key={grant.grantId} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-background p-3 text-sm">
                  <div>
                    <p className="font-semibold">{grant.doctorName}</p>
                    <p className="text-xs text-muted-foreground">Scope: {grant.scope} · {grant.revokedAt ? 'Revoked' : 'Active'}</p>
                  </div>
                  {!grant.revokedAt && (
                    <Button size="sm" variant="outline" className="h-8 bg-card" onClick={() => void handleRevoke(grant.grantId)}>
                      Revoke
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  )
}

function DoctorPortalSection({ token }: { token: string }) {
  const [workspace, setWorkspace] = useState<DoctorWorkspace | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [medicineText, setMedicineText] = useState('Synthetic Eye Drops (Demo)')
  const [recurrence, setRecurrence] = useState<'once_daily' | 'twice_daily' | 'weekdays_only'>('once_daily')

  async function refresh() {
    setLoading(true)
    setError('')
    try {
      setWorkspace(await fetchDoctorWorkspace(token))
    } catch (err) {
      setError(err instanceof DemoApiError ? (err.detail ?? err.message) : 'Failed to load doctor workspace.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    let active = true
    fetchDoctorWorkspace(token)
      .then((ws) => {
        if (!active) return
        setWorkspace(ws)
        setError('')
      })
      .catch((err) => {
        if (!active) return
        setError(err instanceof DemoApiError ? (err.detail ?? err.message) : 'Failed to load doctor workspace.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [token])

  async function handleStartConsult(patientId: string) {
    setNotice('')
    await createDoctorConsultation(token, patientId, 'Synthetic RLS-verified consultation note.')
    setNotice('Consultation opened.')
    await refresh()
  }

  async function handleFinalize(consultationId: string) {
    setNotice('')
    await finalizeDoctorConsultation(token, consultationId)
    setNotice('Consultation finalized atomically via CALL pr_finalize_consultation.')
    await refresh()
  }

  async function handleIssueRx(patientId: string) {
    setNotice('')
    await issueDoctorPrescription(token, {
      patientId,
      medicineText,
      doseAmount: 1,
      doseUnit: 'dose',
      recurrenceCode: recurrence,
      durationDays: 5,
    })
    setNotice('Draft prescription created (awaiting confirmation).')
    await refresh()
  }

  async function handleConfirmRx(prescriptionId: string) {
    setNotice('')
    await confirmDoctorPrescription(token, prescriptionId)
    setNotice('Prescription confirmed via CALL pr_confirm_prescription — schedules & dose events generated.')
    await refresh()
  }

  if (loading) return <Panel><Feedback>Loading RLS-filtered doctor workspace…</Feedback></Panel>

  return (
    <div className="space-y-5">
      {error && <Feedback tone="error">{error}</Feedback>}
      {notice && <div role="status" className="rounded-xl border border-primary/25 bg-secondary px-4 py-3 text-sm font-medium text-secondary-foreground">{notice}</div>}

      <Panel className="space-y-4">
        <PanelHeading
          title="Shared patients (PostgreSQL RLS enforced)"
          action={<Badge variant={workspace?.doctor.verified ? 'default' : 'outline'}>{workspace?.doctor.verified ? 'Verified doctor' : 'Unverified'}</Badge>}
        />
        <p className="text-xs text-muted-foreground">
          Only patients with an active, unrevoked <code>record_access_grant</code> appear here.
        </p>
        {!workspace?.sharedPatients.length ? (
          <p className="text-sm text-muted-foreground">No patients have granted record access to your account.</p>
        ) : (
          <div className="space-y-3">
            <div className="grid gap-2 sm:grid-cols-[1fr_11rem]">
              <Input value={medicineText} onChange={(e) => setMedicineText(e.currentTarget.value)} aria-label="Synthetic medicine" className="h-10 bg-card" />
              <select
                aria-label="Recurrence schedule"
                value={recurrence}
                onChange={(e) => setRecurrence(e.currentTarget.value as 'once_daily' | 'twice_daily' | 'weekdays_only')}
                className="h-10 rounded-lg border bg-card px-3 text-sm"
              >
                <option value="once_daily">once_daily (bulk)</option>
                <option value="twice_daily">twice_daily (bulk)</option>
                <option value="weekdays_only">weekdays_only (cursor)</option>
              </select>
            </div>
            <ul className="space-y-2.5">
              {workspace.sharedPatients.map((patient) => (
                <li key={patient.patientId} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-background p-3">
                  <div>
                    <p className="font-semibold text-sm">{patient.fullName}</p>
                    <p className="text-xs text-muted-foreground">{patient.district ?? 'Unspecified'} · Lang: {patient.preferredLanguage}</p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button size="sm" variant="outline" className="h-9 bg-card" onClick={() => void handleStartConsult(patient.patientId)}>
                      <Stethoscope className="size-3.5" aria-hidden="true" /> Open consult
                    </Button>
                    <Button size="sm" className="h-9" onClick={() => void handleIssueRx(patient.patientId)}>
                      <Pill className="size-3.5" aria-hidden="true" /> Issue Rx
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Panel>

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel className="space-y-3">
          <PanelHeading title="Consultations" />
          <ul className="space-y-2">
            {workspace?.consultations.map((c) => (
              <li key={c.consultationId} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-background p-3 text-sm">
                <div>
                  <p className="font-semibold">{c.summaryNote || 'Consultation'}</p>
                  <p className="text-xs text-muted-foreground">{c.status}</p>
                </div>
                {c.status === 'open' && (
                  <Button size="sm" onClick={() => void handleFinalize(c.consultationId)}>Finalize (PR-03)</Button>
                )}
              </li>
            ))}
          </ul>
        </Panel>

        <Panel className="space-y-3">
          <PanelHeading title="Prescriptions" />
          <ul className="space-y-2">
            {workspace?.prescriptions.map((rx) => (
              <li key={rx.prescriptionId} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-background p-3 text-sm">
                <div>
                  <p className="font-mono text-xs">{rx.prescriptionId.slice(0, 8)}…</p>
                  <p className="text-xs text-muted-foreground">Status: {rx.status}</p>
                </div>
                {rx.status !== 'confirmed' && (
                  <Button size="sm" onClick={() => void handleConfirmRx(rx.prescriptionId)}>Confirm (PR-02)</Button>
                )}
              </li>
            ))}
          </ul>
        </Panel>
      </div>
    </div>
  )
}

function AdminPortalSection({ token }: { token: string }) {
  const [overview, setOverview] = useState<AdminOverview | null>(null)
  const [analytics, setAnalytics] = useState<AnalyticsReport | null>(null)
  const [loading, setLoading] = useState(true)

  async function refresh() {
    setLoading(true)
    try {
      const [ov, rep] = await Promise.all([fetchAdminOverview(token), fetchAnalyticsReport(token)])
      setOverview(ov)
      setAnalytics(rep)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    let active = true
    Promise.all([fetchAdminOverview(token), fetchAnalyticsReport(token)])
      .then(([ov, rep]) => {
        if (!active) return
        setOverview(ov)
        setAnalytics(rep)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [token])

  async function toggleVerify(doctorId: string, verified: boolean) {
    await setDoctorVerified(token, doctorId, !verified)
    await refresh()
  }

  if (loading) return <Panel><Feedback>Loading admin governance & analytical views…</Feedback></Panel>

  return (
    <div className="space-y-5">
      <div className="grid gap-5 lg:grid-cols-2">
        <Panel className="space-y-3">
          <PanelHeading title="Doctor verification governance" />
          <ul className="space-y-2">
            {overview?.doctors.map((doc) => (
              <li key={doc.doctorId} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-background p-3 text-sm">
                <div>
                  <p className="font-semibold">{doc.fullName}</p>
                  <p className="text-xs text-muted-foreground">{doc.registrationNo}</p>
                </div>
                <Button size="sm" variant={doc.verified ? 'outline' : 'default'} onClick={() => void toggleVerify(doc.doctorId, doc.verified)}>
                  {doc.verified ? <><CheckCircle2 className="size-3.5" /> Verified</> : 'Verify doctor'}
                </Button>
              </li>
            ))}
          </ul>
        </Panel>

        <Panel className="space-y-3">
          <PanelHeading title="Analytical SQL reports (Q06–Q10)" action={<IconTile icon={BarChart3} />} />
          <div className="space-y-3 text-xs">
            <div>
              <p className="font-semibold text-sm mb-1">Q09 · Adherence by schedule (V06)</p>
              {analytics?.q09AdherenceBySchedule.map((row) => (
                <div key={row.recurrenceCode} className="flex justify-between rounded bg-background px-2.5 py-1.5 mb-1">
                  <span>{row.recurrenceCode}</span>
                  <span>{row.takenEvents}/{row.totalEvents} ({row.adherencePct ?? 0}%)</span>
                </div>
              ))}
            </div>
            <div>
              <p className="font-semibold text-sm mb-1">Q06 · District booking DENSE_RANK</p>
              {analytics?.q06DoctorDistrictRanking.slice(0, 5).map((row, idx) => (
                <div key={`${row.district}-${row.doctorName}-${idx}`} className="flex justify-between rounded bg-background px-2.5 py-1.5 mb-1">
                  <span>#{row.districtRank} {row.doctorName} ({row.district})</span>
                  <span>{row.confirmedBookings} bookings</span>
                </div>
              ))}
            </div>
          </div>
        </Panel>
      </div>

      <Panel className="space-y-3">
        <PanelHeading title="Append-only audit trail (TR-02, TR-04, Procedures)" />
        <div className="space-y-1.5 text-xs">
          {overview?.auditEvents.slice(0, 8).map((ev) => (
            <div key={ev.auditId} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-background px-3 py-2">
              <span><strong>{ev.entityType}</strong> · <code>{ev.action}</code></span>
              <span className="font-mono text-muted-foreground">{JSON.stringify(ev.metadata)}</span>
            </div>
          ))}
        </div>
      </Panel>
    </div>
  )
}
