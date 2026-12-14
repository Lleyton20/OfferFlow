export interface PrepTrack {
  track: string
  label: string
  oaPatterns: { pattern: string; practice: string; url: string }[]
  mockQuestions: string[]
}

export const PREP_TRACKS: PrepTrack[] = [
  {
    track: 'swe',
    label: 'Software Engineering',
    oaPatterns: [
      { pattern: 'Arrays, hash maps, two pointers', practice: 'NeetCode roadmap', url: 'https://neetcode.io/roadmap' },
      { pattern: 'Trees, graphs, BFS/DFS', practice: 'LeetCode study plans', url: 'https://leetcode.com/studyplan/' },
      { pattern: 'Dynamic programming basics', practice: 'NeetCode DP section', url: 'https://neetcode.io/practice' },
    ],
    mockQuestions: [
      'Tell me about a project you shipped and what broke first.',
      'How would you design a URL shortener for a campus club?',
      'Walk me through debugging a production issue you have faced.',
    ],
  },
  {
    track: 'data-science',
    label: 'Data Science',
    oaPatterns: [
      { pattern: 'SQL joins, windows, cohorts', practice: 'DataLemur', url: 'https://datalemur.com/' },
      { pattern: 'A/B test design and pitfalls', practice: 'Kaggle Learn', url: 'https://www.kaggle.com/learn' },
      { pattern: 'Statistics: distributions, p-values', practice: 'StatQuest', url: 'https://statquest.org/' },
    ],
    mockQuestions: [
      'How would you measure whether a new onboarding flow works?',
      'A metric dropped 10% overnight. How do you investigate?',
      'Explain p-values to a product manager.',
    ],
  },
  {
    track: 'ml-ai',
    label: 'Machine Learning / AI',
    oaPatterns: [
      { pattern: 'Train/test leakage and evaluation', practice: 'fast.ai', url: 'https://www.fast.ai/' },
      { pattern: 'Classical ML: bias, variance, metrics', practice: 'DeepLearning.AI', url: 'https://www.deeplearning.ai/' },
      { pattern: 'LLM apps: RAG and evals', practice: 'Hugging Face Learn', url: 'https://huggingface.co/learn' },
    ],
    mockQuestions: [
      'How do you know your model is actually better, not just lucky?',
      'Design an evaluation set for a support chatbot.',
      'When would you not use an LLM?',
    ],
  },
  {
    track: 'security',
    label: 'Security',
    oaPatterns: [
      { pattern: 'Web vulns: XSS, SQLi, auth flaws', practice: 'PortSwigger Academy', url: 'https://portswigger.net/web-security' },
      { pattern: 'Log analysis and detection rules', practice: 'TryHackMe', url: 'https://tryhackme.com/' },
      { pattern: 'Networking fundamentals', practice: 'picoCTF', url: 'https://picoctf.org/' },
    ],
    mockQuestions: [
      'How do you triage a suspicious login alert?',
      'Explain XSS to a non-technical founder.',
      'What makes a detection rule good vs noisy?',
    ],
  },
  {
    track: 'product',
    label: 'Product Management',
    oaPatterns: [
      { pattern: 'Product sense cases', practice: 'Exponent (now Aced)', url: 'https://www.tryexponent.com/' },
      { pattern: 'Metrics and funnels', practice: 'Reforge artifacts', url: 'https://www.reforge.com/artifacts' },
      { pattern: 'Estimation questions', practice: 'Product School', url: 'https://productschool.com/' },
    ],
    mockQuestions: [
      'How would you improve OfferFlow for international students?',
      'Pick a metric for a campus events app and defend it.',
      'Engineering says your feature takes 3 months. What do you do?',
    ],
  },
]

export const STAR_COMPETENCIES = [
  'Ownership',
  'Teamwork',
  'Conflict',
  'Failure and learning',
  'Leadership',
  'Customer focus',
  'Ambiguity',
  'Technical depth',
] as const
