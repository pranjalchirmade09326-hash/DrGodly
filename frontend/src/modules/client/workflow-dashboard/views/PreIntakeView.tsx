'use client';

/**
 * PreIntakeView — automated pre-visit symptom intake and clinical triage screening.
 *
 * Layer: client / workflow-dashboard / views
 *
 * Positioned in the clinical workflow router right before the isolated
 * Patient Focus view. Clinicians review automated AI pre-intake briefings,
 * patient self-reported symptom severity, and connected telemetry before
 * transitioning into the dedicated single-patient examination dashboard.
 */

import React, { useState, useMemo } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bot,
  CalendarDays,
  CheckCircle2,
  ChevronRight,
  ClipboardCheck,
  FileText,
  Heart,
  Scale,
  ShieldCheck,
  Sparkles,
  Thermometer,
  User,
  Users,
} from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  PATIENT_DIRECTORY,
  getPatientRecord,
  type PatientRecord,
} from '../data/mockWorkflowData';
import type { WorkflowRouteId } from '../router/routeTable';

interface PreIntakeViewProps {
  onNavigate: (routeId: WorkflowRouteId, params?: Record<string, string>) => void;
  patientId?: string;
}

const PREINTAKE_MOCK_DATA: Record<
  string,
  {
    chiefComplaint: string;
    painLevel: number;
    symptoms: string[];
    aiSummary: string;
    suggestedCodes: Array<{ code: string; label: string }>;
    flags: string[];
    clearanceStatus: {
      identityVerified: boolean;
      consentSigned: boolean;
      insuranceVerified: boolean;
      vitalsSynced: boolean;
    };
  }
> = {
  'pt-louise': {
    chiefComplaint:
      '3-day history of throbbing bilateral morning cephalalgia with elevated home blood pressure readings (142/88 mmHg).',
    painLevel: 5,
    symptoms: ['Bilateral Headache', 'Home BP > 140/88', 'Mild Lightheadedness', 'No Chest Pain', 'No Dyspnea'],
    aiSummary:
      '30-year-old female presents with subacute vascular headache secondary to hemodynamic variation. Home cuff logs average systolic 142 mmHg over past 72h. Uploaded resting 12-lead ECG normal sinus rhythm. Baseline renal function intact; no focal neurological signs.',
    suggestedCodes: [
      { code: 'I10', label: 'Essential (primary) hypertension' },
      { code: 'G44.209', label: 'Tension-type vascular headache, unspec.' },
    ],
    flags: ['Elevated home systolic reading', 'Follow-up on Amlodipine titration'],
    clearanceStatus: {
      identityVerified: true,
      consentSigned: true,
      insuranceVerified: true,
      vitalsSynced: true,
    },
  },
  'pt-chen': {
    chiefComplaint:
      'Persistent Stage 2 hypertension exacerbation (150/94 mmHg) and routine cardiology protocol follow-up.',
    painLevel: 4,
    symptoms: ['Elevated BP 150/94', 'Occasional Palpitations', 'Sulfa Allergy on File', 'Work Stress'],
    aiSummary:
      '41-year-old male with persistent Stage 2 hypertension not fully controlled on current monotherapy. Wearable logs confirm resting heart rate averaging 88 bpm. Clinician outreach recommended for pharmacotherapy adjustment.',
    suggestedCodes: [
      { code: 'I10', label: 'Essential (primary) hypertension, Stage 2' },
      { code: 'R00.2', label: 'Palpitations' },
    ],
    flags: ['Stage 2 BP range warning', 'Outreach pending'],
    clearanceStatus: {
      identityVerified: true,
      consentSigned: true,
      insuranceVerified: true,
      vitalsSynced: true,
    },
  },
  'pt-sarah': {
    chiefComplaint:
      'Routine cardiovascular review and 90-day lipid panel assessment following statin adjustment.',
    painLevel: 2,
    symptoms: ['Asymptomatic Review', 'Statin Adherence Normal', 'No Muscle Myopathy', 'Target BP 118/76'],
    aiSummary:
      '68-year-old female for outpatient lipid check. Most recent echocardiogram EF 58% with mild diastolic dysfunction. Self-reported adherence to Atorvastatin 40mg and Apixaban 2.5mg is optimal. All safety criteria met.',
    suggestedCodes: [
      { code: 'E78.00', label: 'Pure hypercholesterolemia, unspec.' },
      { code: 'Z79.899', label: 'Other long term (current) drug therapy' },
    ],
    flags: ['Repeat lipid profile in 8 weeks'],
    clearanceStatus: {
      identityVerified: true,
      consentSigned: true,
      insuranceVerified: true,
      vitalsSynced: true,
    },
  },
};

export function PreIntakeView({ onNavigate, patientId }: PreIntakeViewProps) {
  const [selectedPatientId, setSelectedPatientId] = useState<string>(
    patientId ?? 'pt-louise',
  );

  const record: PatientRecord = useMemo(
    () => getPatientRecord(selectedPatientId),
    [selectedPatientId],
  );

  const intakeData =
    PREINTAKE_MOCK_DATA[selectedPatientId] ?? PREINTAKE_MOCK_DATA['pt-louise'];

  const [painLevel, setPainLevel] = useState<number>(intakeData.painLevel);

  const getSeverityBadge = (level: number) => {
    if (level <= 3) {
      return {
        label: 'Mild (1-3)',
        color: 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20',
      };
    }
    if (level <= 6) {
      return {
        label: 'Moderate (4-6)',
        color: 'bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20',
      };
    }
    return {
      label: 'Severe (7-10)',
      color: 'bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20',
    };
  };

  return (
    <div className='dash-view-container space-y-6 animate-in fade-in duration-200'>
      {/* ── Top Header Card with Patient Selection Menu ── */}
      <Card className='dash-header-card p-5 sm:p-6 rounded-2xl border border-border/80 shadow-xs hover:shadow-md transition-all'>
        <div className='space-y-2'>
          <div className='flex flex-wrap items-center gap-2'>
            <Badge className='bg-teal-500/10 text-teal-700 dark:text-teal-400 border border-teal-500/20 text-xs font-semibold px-2.5 py-0.5 rounded-full shadow-2xs'>
              <ClipboardCheck className='size-3.5 mr-1 shrink-0' />
              Workflow Stage 03 · Pre-Intake Visit
            </Badge>
            <Badge variant='outline' className='text-xs font-semibold text-muted-foreground'>
              Automated Triage Cleared
            </Badge>
          </div>
          <h1 className='dash-page-title text-foreground tracking-tight'>
            Pre-Intake Clinical Visit & Provider Briefing
          </h1>
          <p className='dash-caption text-xs text-muted-foreground max-w-3xl leading-relaxed'>
            Review the automated AI symptom intake and connected wearable telemetry
            ahead of examination. Once verified, transition directly to the isolated
            Patient Focus Dashboard.
          </p>
        </div>

        {/* Patient Selection Pills */}
        <div className='flex flex-col gap-2 shrink-0 pt-2 md:pt-0'>
          <span className='text-[11px] font-bold uppercase tracking-wider text-muted-foreground'>
            Select Patient Record:
          </span>
          <div className='flex flex-wrap items-center gap-1.5'>
            {PATIENT_DIRECTORY.map((p) => {
              const isSelected = p.id === selectedPatientId;
              return (
                <button
                  key={p.id}
                  type='button'
                  onClick={() => {
                    setSelectedPatientId(p.id);
                    setPainLevel(PREINTAKE_MOCK_DATA[p.id]?.painLevel ?? 3);
                  }}
                  className={`text-xs px-3 py-1.5 rounded-xl font-bold transition-all shadow-2xs active:scale-[0.98] ${
                    isSelected
                      ? 'bg-primary text-primary-foreground shadow-xs'
                      : 'bg-card border border-border text-muted-foreground hover:bg-muted hover:text-foreground'
                  }`}
                >
                  {p.name}
                </button>
              );
            })}
          </div>
        </div>
      </Card>

      {/* ── Patient Snapshot Bar ── */}
      <div className='flex flex-wrap items-center justify-between gap-4 p-4 rounded-2xl bg-card border border-border/80 shadow-xs'>
        <div className='flex items-center gap-3.5'>
          <div className='flex size-11 shrink-0 items-center justify-center rounded-2xl bg-teal-500/10 text-teal-700 dark:text-teal-400 font-bold text-sm border border-teal-500/20 shadow-2xs'>
            {record.initials}
          </div>
          <div>
            <div className='flex items-center gap-2'>
              <h2 className='text-sm sm:text-base font-bold text-foreground'>
                {record.name}
              </h2>
              <span className='text-xs font-medium text-muted-foreground'>
                (Age: {record.age} · {record.sex} · MRN #{record.mrn})
              </span>
            </div>
            <p className='text-xs text-muted-foreground mt-0.5'>
              Plan: <span className='font-semibold text-foreground'>{record.plan}</span> · Attending: {record.primaryClinician}
            </p>
          </div>
        </div>

        <div className='flex items-center gap-2'>
          <Button
            size='sm'
            onClick={() => onNavigate('patient', { id: record.id })}
            className='dash-btn-primary h-9 px-4 rounded-xl text-xs font-semibold shadow-xs'
          >
            <span>Open Patient Focus</span>
            <ArrowRight className='size-3.5 ml-1.5 shrink-0' />
          </Button>
        </div>
      </div>

      {/* ── Main Two-Column Clinical Intake Grid ── */}
      <div className='grid grid-cols-1 gap-6 lg:grid-cols-12 items-start'>
        {/* Left Column: Chief Complaint, Vitals & Pain Scale */}
        <div className='space-y-6 lg:col-span-7'>
          {/* Chief Complaint Card */}
          <Card className='dash-card p-5 sm:p-6 rounded-2xl border border-border/80 shadow-xs space-y-4'>
            <div className='flex items-center justify-between pb-3 border-b border-border/60'>
              <div className='flex items-center gap-2'>
                <div className='p-2 rounded-xl bg-blue-500/10 text-blue-600 dark:text-blue-400'>
                  <FileText className='size-4' />
                </div>
                <h3 className='dash-section-title text-foreground'>Chief Complaint & Intake</h3>
              </div>
              <Badge className='bg-blue-500/10 text-blue-700 dark:text-blue-400 border-blue-500/20 text-xs font-semibold'>
                Self-Reported
              </Badge>
            </div>

            <div className='space-y-3'>
              <div className='p-3.5 rounded-xl bg-muted/40 border border-border/60 text-xs sm:text-sm text-foreground leading-relaxed'>
                &ldquo;{intakeData.chiefComplaint}&rdquo;
              </div>

              <div>
                <span className='text-xs font-bold text-muted-foreground uppercase tracking-wider block mb-2'>
                  Reported Symptom Tags:
                </span>
                <div className='flex flex-wrap gap-1.5'>
                  {intakeData.symptoms.map((tag) => (
                    <span
                      key={tag}
                      className='inline-flex items-center text-xs font-semibold px-2.5 py-1 rounded-xl bg-card border border-border/80 text-foreground shadow-2xs'
                    >
                      ✓ {tag}
                    </span>
                  ))}
                </div>
              </div>

              {/* Interactive Visual Pain Severity Slider */}
              <div className='pt-2 space-y-2 border-t border-border/60'>
                <div className='flex items-center justify-between text-xs font-bold'>
                  <span className='text-muted-foreground'>Patient Pain Severity:</span>
                  <Badge
                    variant='outline'
                    className={`text-xs font-bold px-2 py-0.5 rounded-full border shadow-2xs ${getSeverityBadge(painLevel).color}`}
                  >
                    {painLevel} / 10 · {getSeverityBadge(painLevel).label}
                  </Badge>
                </div>
                <input
                  type='range'
                  min={0}
                  max={10}
                  value={painLevel}
                  onChange={(e) => setPainLevel(Number(e.target.value))}
                  className='w-full accent-teal-600 dark:accent-teal-500 h-2 bg-muted rounded-lg cursor-pointer'
                />
                <div className='flex justify-between text-[11px] text-muted-foreground font-semibold'>
                  <span>0 (None)</span>
                  <span>5 (Moderate)</span>
                  <span>10 (Debilitating)</span>
                </div>
              </div>
            </div>
          </Card>

          {/* Connected Device Vitals Card */}
          <Card className='dash-card p-5 sm:p-6 rounded-2xl border border-border/80 shadow-xs space-y-4'>
            <div className='flex items-center justify-between pb-3 border-b border-border/60'>
              <div className='flex items-center gap-2'>
                <div className='p-2 rounded-xl bg-rose-500/10 text-rose-600 dark:text-rose-400'>
                  <Heart className='size-4' />
                </div>
                <h3 className='dash-section-title text-foreground'>Pre-Screening Biometric Vitals</h3>
              </div>
              <Badge className='bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20 text-xs font-semibold'>
                Synced 42m ago
              </Badge>
            </div>

            <div className='grid grid-cols-2 sm:grid-cols-4 gap-3'>
              {record.vitals.map((v) => (
                <div
                  key={v.key}
                  className='p-3.5 rounded-xl border border-border/70 bg-muted/20 space-y-1'
                >
                  <span className='text-[11px] font-bold uppercase text-muted-foreground block truncate'>
                    {v.label}
                  </span>
                  <div className='dash-metric-text text-lg sm:text-xl font-extrabold text-foreground'>
                    {v.value}{' '}
                    <span className='text-[11px] font-semibold text-muted-foreground'>
                      {v.unit}
                    </span>
                  </div>
                  <span
                    className={`inline-block text-[10px] font-bold px-2 py-0.5 rounded-full border ${
                      v.status === 'critical'
                        ? 'bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20'
                        : v.status === 'elevated'
                        ? 'bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20'
                        : 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20'
                    }`}
                  >
                    {v.status.toUpperCase()}
                  </span>
                </div>
              ))}
            </div>
          </Card>
        </div>

        {/* Right Column: AI Clinical Copilot & Clearance Checklist */}
        <div className='space-y-6 lg:col-span-5'>
          {/* AI Clinical Copilot Briefing */}
          <Card className='dash-card p-5 sm:p-6 rounded-2xl border border-teal-200/80 dark:border-teal-800/60 bg-gradient-to-br from-card via-card to-teal-500/5 shadow-xs space-y-4'>
            <div className='flex items-center justify-between pb-3 border-b border-border/60'>
              <div className='flex items-center gap-2'>
                <div className='p-2 rounded-xl bg-teal-500/10 text-teal-600 dark:text-teal-400'>
                  <Sparkles className='size-4' />
                </div>
                <h3 className='dash-section-title text-foreground'>AI Encounter Briefing</h3>
              </div>
              <Badge className='bg-teal-500/10 text-teal-700 dark:text-teal-400 border-teal-500/20 text-xs font-semibold'>
                Gemini 2.5 Medical
              </Badge>
            </div>

            <div className='space-y-3.5'>
              <p className='text-xs sm:text-sm text-foreground leading-relaxed bg-card p-3.5 rounded-xl border border-border/60'>
                {intakeData.aiSummary}
              </p>

              <div>
                <span className='text-xs font-bold text-muted-foreground uppercase tracking-wider block mb-2'>
                  Suggested Diagnostic Codes:
                </span>
                <div className='space-y-1.5'>
                  {intakeData.suggestedCodes.map((c) => (
                    <div
                      key={c.code}
                      className='flex items-center justify-between p-2 rounded-lg bg-muted/40 border border-border/50 text-xs'
                    >
                      <span className='font-mono font-bold text-primary'>{c.code}</span>
                      <span className='text-muted-foreground text-[11px]'>{c.label}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <span className='text-xs font-bold text-rose-600 dark:text-rose-400 uppercase tracking-wider block mb-1.5'>
                  Clinical Flags:
                </span>
                <ul className='space-y-1 text-xs text-muted-foreground'>
                  {intakeData.flags.map((flag, idx) => (
                    <li key={idx} className='flex items-center gap-1.5 text-foreground font-medium'>
                      <AlertTriangle className='size-3.5 text-amber-500 shrink-0' />
                      <span>{flag}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </Card>

          {/* Clearance Checklist & Action Card */}
          <Card className='dash-card p-5 sm:p-6 rounded-2xl border border-border/80 shadow-xs space-y-4'>
            <div className='flex items-center justify-between pb-3 border-b border-border/60'>
              <div className='flex items-center gap-2'>
                <div className='p-2 rounded-xl bg-emerald-500/10 text-emerald-600 dark:text-emerald-400'>
                  <ShieldCheck className='size-4' />
                </div>
                <h3 className='dash-section-title text-foreground'>Pre-Visit Clearance</h3>
              </div>
              <Badge className='bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border-emerald-500/20 text-xs font-semibold'>
                4 / 4 Cleared
              </Badge>
            </div>

            <div className='space-y-2 text-xs'>
              <div className='flex items-center justify-between p-2 rounded-lg bg-emerald-500/5 border border-emerald-500/15'>
                <span className='font-semibold text-foreground'>Patient Identity Verified</span>
                <CheckCircle2 className='size-4 text-emerald-600' />
              </div>
              <div className='flex items-center justify-between p-2 rounded-lg bg-emerald-500/5 border border-emerald-500/15'>
                <span className='font-semibold text-foreground'>Telehealth Consent On File</span>
                <CheckCircle2 className='size-4 text-emerald-600' />
              </div>
              <div className='flex items-center justify-between p-2 rounded-lg bg-emerald-500/5 border border-emerald-500/15'>
                <span className='font-semibold text-foreground'>Insurance Copay Cleared ($0)</span>
                <CheckCircle2 className='size-4 text-emerald-600' />
              </div>
              <div className='flex items-center justify-between p-2 rounded-lg bg-emerald-500/5 border border-emerald-500/15'>
                <span className='font-semibold text-foreground'>Connected Vitals Synced</span>
                <CheckCircle2 className='size-4 text-emerald-600' />
              </div>
            </div>

            {/* Transition Navigation Buttons */}
            <div className='space-y-2 pt-2 border-t border-border/60'>
              <Button
                onClick={() => onNavigate('patient', { id: record.id })}
                className='dash-btn-primary w-full h-10 rounded-xl text-xs font-bold shadow-xs'
              >
                <span>Proceed to Patient Focus Dashboard</span>
                <ArrowRight className='size-3.5 ml-1.5 shrink-0' />
              </Button>
              <div className='grid grid-cols-2 gap-2'>
                <Button
                  variant='outline'
                  size='sm'
                  onClick={() => onNavigate('patients')}
                  className='dash-btn-inline h-9 rounded-xl text-xs font-semibold border-border'
                >
                  <Users className='size-3.5 mr-1.5' />
                  Directory
                </Button>
                <Button
                  variant='outline'
                  size='sm'
                  onClick={() => onNavigate('appointments')}
                  className='dash-btn-inline h-9 rounded-xl text-xs font-semibold border-border'
                >
                  <CalendarDays className='size-3.5 mr-1.5' />
                  Appointments
                </Button>
              </div>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
