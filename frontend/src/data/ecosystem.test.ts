import { describe, expect, it } from 'vitest'
import { PROGRAMS, ROADMAPS } from './ecosystem'

const TRACKS = ['swe', 'data-science', 'ml-ai', 'security', 'product', 'f1-visa']

function expectHttpsUrl(url: string) {
  const parsed = new URL(url)
  expect(parsed.protocol).toBe('https:')
  expect(parsed.hostname).toContain('.')
}

describe('ROADMAPS data integrity', () => {
  it('has the six expected roadmaps with unique ids', () => {
    expect(ROADMAPS.map((r) => r.id).sort()).toEqual(
      ['data-science', 'f1-visa', 'ml-ai', 'product', 'security', 'swe'].sort(),
    )
    expect(new Set(ROADMAPS.map((r) => r.id)).size).toBe(ROADMAPS.length)
  })

  it('each roadmap has a valid track, description, and 7-10 steps', () => {
    for (const roadmap of ROADMAPS) {
      expect(TRACKS).toContain(roadmap.track)
      expect(roadmap.title.trim().length).toBeGreaterThan(0)
      expect(roadmap.description.trim().length).toBeGreaterThan(0)
      expect(roadmap.steps.length).toBeGreaterThanOrEqual(7)
      expect(roadmap.steps.length).toBeLessThanOrEqual(10)
    }
  })

  it('step ids are globally unique and every step is complete', () => {
    const stepIds = ROADMAPS.flatMap((r) => r.steps.map((s) => s.id))
    expect(new Set(stepIds).size).toBe(stepIds.length)

    for (const roadmap of ROADMAPS) {
      for (const step of roadmap.steps) {
        expect(step.title.trim().length).toBeGreaterThan(0)
        expect(step.what.trim().length).toBeGreaterThan(0)
        expect(step.estimate.trim().length).toBeGreaterThan(0)
        expect(step.resources.length).toBeGreaterThan(0)
        for (const resource of step.resources) {
          expect(resource.label.trim().length).toBeGreaterThan(0)
          expectHttpsUrl(resource.url)
        }
        expect(step.offerflowFeature.label.trim().length).toBeGreaterThan(0)
        expect(step.offerflowFeature.path.startsWith('/')).toBe(true)
      }
    }
  })

  it('the F-1 roadmap carries the DSO / dates-not-documents disclaimer', () => {
    const f1 = ROADMAPS.find((r) => r.id === 'f1-visa')
    expect(f1).toBeDefined()
    expect(f1?.note).toContain('DSO')
    expect(f1?.note?.toLowerCase()).toContain('dates, not documents')
    const stepTitles = f1?.steps.map((s) => s.title.toLowerCase()).join(' ')
    for (const keyword of ['cpt', 'opt', 'stem', 'h-1b', 'green card']) {
      expect(stepTitles).toContain(keyword)
    }
  })
})

describe('PROGRAMS data integrity', () => {
  it('has unique ids and includes the expected directory entries', () => {
    expect(new Set(PROGRAMS.map((p) => p.id)).size).toBe(PROGRAMS.length)
    const ids = PROGRAMS.map((p) => p.id)
    for (const expected of [
      'codepath',
      'colorstack',
      'nsbe',
      'shpe',
      'rewriting-the-code',
      'mlh',
      'out-in-tech',
      'anitab',
      'grace-hopper',
      'afrotech',
      'linkedin',
      'handshake',
      'interstride',
      'adplist',
      'mentorcruise',
    ]) {
      expect(ids).toContain(expected)
    }
  })

  it('every program is complete with https url, tracks, and identities', () => {
    for (const program of PROGRAMS) {
      expect(program.name.trim().length).toBeGreaterThan(0)
      expectHttpsUrl(program.url)
      expect(program.whatItOffers.trim().length).toBeGreaterThan(0)
      expect(program.whoFor.trim().length).toBeGreaterThan(0)
      expect(program.tracks.length).toBeGreaterThan(0)
      for (const track of program.tracks) {
        expect(TRACKS).toContain(track)
      }
      expect(program.identities.length).toBeGreaterThan(0)
      expect(typeof program.mentorship).toBe('boolean')
    }
  })

  it('every deadline note tells users to verify current dates', () => {
    for (const program of PROGRAMS) {
      expect(program.deadlineNote.toLowerCase()).toContain('verify current dates')
    }
  })
})
