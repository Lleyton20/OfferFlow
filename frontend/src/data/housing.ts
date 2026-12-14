export interface CityGuide {
  city: string
  typicalRoom: string
  whereStudentsLook: string[]
  transitNote: string
}

/** Typical ranges are rough summer-sublet estimates for a room, not listings.
 * Always verify current prices and the lease before paying anything. */
export const CITY_GUIDES: CityGuide[] = [
  {
    city: 'San Francisco Bay Area',
    typicalRoom: '$1,200–$2,000/mo (estimate)',
    whereStudentsLook: ['University summer housing (USF, SJSU, Berkeley)', 'Intern sublet groups', 'Company intern channels'],
    transitNote: 'BART/Caltrain commute can be cheaper than living downtown; check the last train time.',
  },
  {
    city: 'Seattle',
    typicalRoom: '$900–$1,500/mo (estimate)',
    whereStudentsLook: ['UW summer housing', 'South Lake Union / Capitol Hill sublets', 'Intern housing groups'],
    transitNote: 'Light rail + bus pass often included in intern packages; ask your recruiter.',
  },
  {
    city: 'New York City',
    typicalRoom: '$1,400–$2,400/mo (estimate)',
    whereStudentsLook: ['NYU / Columbia summer housing', 'Brooklyn & Queens sublets', 'Intern housing programs'],
    transitNote: 'A monthly MetroCard/OMNY cap beats rent savings far from a subway line.',
  },
  {
    city: 'Austin',
    typicalRoom: '$700–$1,200/mo (estimate)',
    whereStudentsLook: ['UT Austin West Campus sublets', 'North Loop / Hyde Park rooms', 'Intern groups'],
    transitNote: 'Heat is real: confirm AC works and ask about utility costs in summer.',
  },
  {
    city: 'Chicago',
    typicalRoom: '$800–$1,400/mo (estimate)',
    whereStudentsLook: ['UIC / DePaul summer housing', 'Logan Square / Pilsen sublets', 'Intern housing groups'],
    transitNote: 'Live near an L line for your office; winter leases sublet cheaper in summer.',
  },
  {
    city: 'Atlanta',
    typicalRoom: '$700–$1,200/mo (estimate)',
    whereStudentsLook: ['Georgia Tech summer housing', 'Midtown sublets', 'HBCU intern networks'],
    transitNote: 'MARTA rail is limited; check the actual bus/train commute, not just miles.',
  },
  {
    city: 'Boston',
    typicalRoom: '$1,100–$1,900/mo (estimate)',
    whereStudentsLook: ['BU / Northeastern summer housing', 'Allston / Somerville sublets', 'Intern groups'],
    transitNote: 'September lease cycle means summer sublets are plentiful — and negotiable.',
  },
  {
    city: 'Washington DC',
    typicalRoom: '$1,000–$1,700/mo (estimate)',
    whereStudentsLook: ['GW / American summer housing', 'Arlington / Alexandria sublets', 'Intern housing programs'],
    transitNote: 'Metro proximity matters more than DC vs Virginia; price both sides of the river.',
  },
]

export const SCAM_SAFETY_CHECKLIST = [
  'Never wire money or pay by gift card / crypto — legitimate landlords take traceable payment.',
  'Video-tour the exact unit and ask the person to show the street/building entrance.',
  'Verify the lease: names, dates, address, and that subletting is allowed.',
  'If the price is far below every other listing in the city, it is probably a scam.',
  'Do not share passport, SEVIS, or bank details to "hold" a room.',
  'Meet roommates on video first; agree on guests, quiet hours, and cleaning before signing.',
]
