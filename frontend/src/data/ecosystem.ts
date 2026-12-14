/**
 * Curated content for the ecosystem hub: career roadmaps and a directory
 * of programs/communities. External links were checked for reachability
 * when this file was created; programs change dates and offerings often,
 * so deadline notes tell users to verify current details at the source.
 */

export type EcosystemTrack =
  | 'swe'
  | 'data-science'
  | 'ml-ai'
  | 'security'
  | 'product'
  | 'f1-visa'

export interface RoadmapResource {
  label: string
  url: string
}

export interface OfferFlowFeature {
  label: string
  /** In-app route, e.g. '/dashboard'. */
  path: string
}

export interface RoadmapStep {
  id: string
  title: string
  /** What to actually do in this step, in plain language. */
  what: string
  resources: RoadmapResource[]
  /** Rough time estimate, e.g. '4-6 weeks'. */
  estimate: string
  offerflowFeature: OfferFlowFeature
}

export interface Roadmap {
  id: string
  title: string
  track: EcosystemTrack
  description: string
  steps: RoadmapStep[]
  /** Optional caution/disclaimer shown with the roadmap. */
  note?: string
}

export interface EcosystemProgram {
  id: string
  name: string
  url: string
  whatItOffers: string
  whoFor: string
  tracks: EcosystemTrack[]
  /** Communities the program is built for; ['All students'] if general. */
  identities: string[]
  deadlineNote: string
  /** True when structured mentorship is a core offering. */
  mentorship: boolean
}

export const ROADMAPS: Roadmap[] = [
  {
    id: 'swe',
    title: 'Software Engineering',
    track: 'swe',
    description:
      'From data structures to a signed offer: build fundamentals, ship projects people can see, then run a steady application and interview loop.',
    steps: [
      {
        id: 'swe-foundations',
        title: 'Pick a language and learn the tools',
        what: 'Get comfortable in one language (Python, Java, TypeScript, or C++), plus Git, the command line, and an editor. Depth in one language beats dabbling in five.',
        resources: [
          { label: 'roadmap.sh', url: 'https://roadmap.sh' },
          { label: 'CS50x (Harvard, free)', url: 'https://cs50.harvard.edu/x/' },
          { label: 'Missing Semester (MIT)', url: 'https://missing.csail.mit.edu' },
        ],
        estimate: '4-8 weeks',
        offerflowFeature: { label: 'Ask the assistant where to start', path: '/assistant' },
      },
      {
        id: 'swe-dsa',
        title: 'Data structures & algorithms',
        what: 'Work pattern by pattern (arrays, hash maps, two pointers, trees, graphs, DP) instead of random problems. Re-solve problems you missed a week later.',
        resources: [
          { label: 'NeetCode roadmap & practice', url: 'https://neetcode.io/practice' },
          { label: 'LeetCode', url: 'https://leetcode.com' },
        ],
        estimate: '8-12 weeks, then ongoing',
        offerflowFeature: { label: 'Log interview prep sessions', path: '/interviews' },
      },
      {
        id: 'swe-projects',
        title: 'Build projects real people can use',
        what: 'Ship 2-3 finished projects with a README, tests, and a live demo or clear screenshots. A small app real users touch beats a big unfinished clone.',
        resources: [
          { label: 'The Odin Project (free)', url: 'https://www.theodinproject.com' },
          { label: 'freeCodeCamp', url: 'https://www.freecodecamp.org' },
          { label: 'GitHub Skills', url: 'https://skills.github.com' },
        ],
        estimate: '6-10 weeks',
        offerflowFeature: { label: 'Keep project bullets on your resumes', path: '/resumes' },
      },
      {
        id: 'swe-resume',
        title: 'Resume that survives a 10-second scan',
        what: 'One page. Lead each bullet with what the thing is and who it serves, then the technical work and an honest result. Keep links clickable.',
        resources: [
          { label: 'Tech Interview Handbook: resume guide', url: 'https://www.techinterviewhandbook.org' },
        ],
        estimate: '1-2 weeks',
        offerflowFeature: { label: 'Manage resume versions', path: '/resumes' },
      },
      {
        id: 'swe-apply',
        title: 'Apply early, apply in batches',
        what: 'Internship and new-grad postings open months ahead and close quietly. Apply in weekly batches, tailor lightly, and track every application so nothing falls through.',
        resources: [
          { label: 'Handshake', url: 'https://joinhandshake.com' },
          { label: 'LinkedIn', url: 'https://www.linkedin.com' },
        ],
        estimate: 'Ongoing, weekly batches',
        offerflowFeature: { label: 'Track every application', path: '/dashboard' },
      },
      {
        id: 'swe-oa',
        title: 'Online assessments',
        what: 'Practice under a timer in the same format companies use. Read all questions first, bank the easy points, and test edge cases before submitting.',
        resources: [
          { label: 'NeetCode practice', url: 'https://neetcode.io/practice' },
          { label: 'LeetCode', url: 'https://leetcode.com' },
        ],
        estimate: '2-4 weeks of timed practice',
        offerflowFeature: { label: 'Watch OA deadlines', path: '/dashboard' },
      },
      {
        id: 'swe-interview',
        title: 'Interviews: technical + behavioral',
        what: 'Think out loud, clarify before coding, and prepare 4-5 honest stories (a bug, a conflict, a deadline) you can adapt to any behavioral question.',
        resources: [
          { label: 'Tech Interview Handbook', url: 'https://www.techinterviewhandbook.org' },
          { label: 'interviewing.io', url: 'https://interviewing.io' },
          { label: 'Exponent (now Aced)', url: 'https://www.tryexponent.com' },
        ],
        estimate: '4-8 weeks',
        offerflowFeature: { label: 'Prepare with the question bank', path: '/interviews' },
      },
      {
        id: 'swe-offer',
        title: 'Compare and negotiate the offer',
        what: 'Compare total compensation, team, location, and growth — not just salary. It is normal to ask for time and to negotiate respectfully with data.',
        resources: [{ label: 'Levels.fyi compensation data', url: 'https://www.levels.fyi' }],
        estimate: '1-2 weeks',
        offerflowFeature: { label: 'Review your pipeline in analytics', path: '/analytics' },
      },
    ],
  },
  {
    id: 'data-science',
    title: 'Data Science & Analytics',
    track: 'data-science',
    description:
      'SQL, Python, statistics, and storytelling with data — aimed at data analyst and data science internships and first roles.',
    steps: [
      {
        id: 'ds-sql',
        title: 'SQL first',
        what: 'Most data interviews start with SQL. Master joins, aggregation, window functions, and writing queries that answer a business question, not just return rows.',
        resources: [
          { label: 'DataLemur SQL practice', url: 'https://datalemur.com' },
          { label: 'Kaggle Learn: Intro to SQL', url: 'https://www.kaggle.com/learn' },
        ],
        estimate: '3-5 weeks',
        offerflowFeature: { label: 'Discover data roles', path: '/discover' },
      },
      {
        id: 'ds-python',
        title: 'Python for data: pandas & notebooks',
        what: 'Clean, reshape, and explore real datasets in pandas. Learn to check your data before you trust it: missing values, duplicates, weird outliers.',
        resources: [
          { label: 'Kaggle Learn', url: 'https://www.kaggle.com/learn' },
          { label: 'pandas getting started', url: 'https://pandas.pydata.org/docs/getting_started/index.html' },
        ],
        estimate: '4-6 weeks',
        offerflowFeature: { label: 'Ask the assistant for a study plan', path: '/assistant' },
      },
      {
        id: 'ds-stats',
        title: 'Statistics you can explain',
        what: 'Distributions, sampling, confidence intervals, hypothesis tests, and A/B testing — well enough to explain them to a non-technical stakeholder.',
        resources: [
          { label: 'StatQuest', url: 'https://statquest.org' },
          { label: 'Kaggle Learn', url: 'https://www.kaggle.com/learn' },
        ],
        estimate: '4-6 weeks',
        offerflowFeature: { label: 'Log prep sessions', path: '/interviews' },
      },
      {
        id: 'ds-visualization',
        title: 'Visualization & dashboards',
        what: 'Turn analysis into a chart or dashboard someone can act on. Practice choosing the right chart and labeling it so it stands alone.',
        resources: [
          { label: 'Kaggle Learn: Data Visualization', url: 'https://www.kaggle.com/learn' },
          { label: 'roadmap.sh: Data Analyst', url: 'https://roadmap.sh/data-analyst' },
        ],
        estimate: '2-4 weeks',
        offerflowFeature: { label: 'See your own pipeline analytics', path: '/analytics' },
      },
      {
        id: 'ds-projects',
        title: 'Portfolio projects with a question',
        what: 'Pick a real question (retention, funnels, pricing), answer it end to end, and write up what you found and what you would do next. Write-up matters as much as code.',
        resources: [
          { label: 'Kaggle competitions & datasets', url: 'https://www.kaggle.com/competitions' },
          { label: 'roadmap.sh: AI & Data Scientist', url: 'https://roadmap.sh/ai-data-scientist' },
        ],
        estimate: '6-8 weeks',
        offerflowFeature: { label: 'Feature projects on your resume', path: '/resumes' },
      },
      {
        id: 'ds-ml-basics',
        title: 'Machine learning basics',
        what: 'Regression, classification, train/test splits, and honest evaluation. Know when a simple model plus good features beats a complex one.',
        resources: [
          { label: 'Kaggle Learn: Intro to ML', url: 'https://www.kaggle.com/learn' },
          { label: 'Google ML Crash Course', url: 'https://developers.google.com/machine-learning/crash-course' },
        ],
        estimate: '4-6 weeks',
        offerflowFeature: { label: 'Ask the assistant to quiz you', path: '/assistant' },
      },
      {
        id: 'ds-apply',
        title: 'Apply and prepare for case questions',
        what: 'Data interviews mix SQL, stats, and product cases ("a metric dropped 10% — what do you check?"). Practice structuring answers out loud.',
        resources: [{ label: 'DataLemur interview questions', url: 'https://datalemur.com' }],
        estimate: 'Ongoing, weekly batches',
        offerflowFeature: { label: 'Track applications and deadlines', path: '/dashboard' },
      },
      {
        id: 'ds-offer',
        title: 'Evaluate the offer',
        what: 'Ask what the team actually does day to day — dashboards, experiments, modeling — and whether there is a mentor. Title alone tells you little in data roles.',
        resources: [{ label: 'Levels.fyi compensation data', url: 'https://www.levels.fyi' }],
        estimate: '1-2 weeks',
        offerflowFeature: { label: 'Compare outcomes in analytics', path: '/analytics' },
      },
    ],
  },
  {
    id: 'ml-ai',
    title: 'Machine Learning & AI',
    track: 'ml-ai',
    description:
      'Math foundations, hands-on modeling, and shipping something real — for ML/AI internships and engineering roles that use models in products.',
    steps: [
      {
        id: 'ml-python-math',
        title: 'Python + the math that matters',
        what: 'Linear algebra, probability, and calculus at the level of intuition: vectors, matrices, gradients, distributions. You need to reason about models, not prove theorems.',
        resources: [
          { label: 'Kaggle Learn', url: 'https://www.kaggle.com/learn' },
          { label: 'StatQuest', url: 'https://statquest.org' },
        ],
        estimate: '6-8 weeks',
        offerflowFeature: { label: 'Ask the assistant for a study plan', path: '/assistant' },
      },
      {
        id: 'ml-classical',
        title: 'Classical ML, done honestly',
        what: 'Andrew Ng-style foundations: regression, classification, trees, regularization, and evaluation. Always hold out a test set and report the metric that matches the problem.',
        resources: [
          {
            label: 'Machine Learning Specialization (DeepLearning.AI / Coursera)',
            url: 'https://www.coursera.org/specializations/machine-learning-introduction',
          },
          { label: 'DeepLearning.AI', url: 'https://www.deeplearning.ai' },
        ],
        estimate: '8-10 weeks',
        offerflowFeature: { label: 'Log prep sessions', path: '/interviews' },
      },
      {
        id: 'ml-deep-learning',
        title: 'Deep learning, hands-on',
        what: 'Train neural nets on real data early. fast.ai teaches top-down: get a model working, then dig into why it works.',
        resources: [
          { label: 'fast.ai course', url: 'https://course.fast.ai' },
          { label: 'PyTorch tutorials', url: 'https://pytorch.org/tutorials/' },
        ],
        estimate: '8-12 weeks',
        offerflowFeature: { label: 'Discover ML/AI roles', path: '/discover' },
      },
      {
        id: 'ml-llms',
        title: 'LLMs and modern AI tooling',
        what: 'Learn how transformers and LLM APIs work, then build with them: prompting, retrieval (RAG), fine-tuning basics, and evaluating outputs instead of vibing.',
        resources: [
          { label: 'Hugging Face Learn', url: 'https://huggingface.co/learn' },
          { label: 'DeepLearning.AI short courses', url: 'https://www.deeplearning.ai' },
          { label: 'roadmap.sh: AI Engineer', url: 'https://roadmap.sh/ai-engineer' },
        ],
        estimate: '4-6 weeks',
        offerflowFeature: { label: 'Try the in-app assistant', path: '/assistant' },
      },
      {
        id: 'ml-projects',
        title: 'Projects with evaluation, not just demos',
        what: 'Ship a model inside a small product and show your evaluation: baseline, metric, error analysis, what failed. That honesty is what separates portfolios.',
        resources: [
          { label: 'Kaggle competitions', url: 'https://www.kaggle.com/competitions' },
          { label: 'Hugging Face Learn', url: 'https://huggingface.co/learn' },
        ],
        estimate: '6-10 weeks',
        offerflowFeature: { label: 'Feature projects on your resume', path: '/resumes' },
      },
      {
        id: 'ml-engineering',
        title: 'ML engineering basics',
        what: 'Serving a model behind an API, versioning data and models, monitoring drift, and basic MLOps. Most ML jobs are engineering jobs with models in them.',
        resources: [
          { label: 'roadmap.sh: AI Engineer', url: 'https://roadmap.sh/ai-engineer' },
          { label: 'PyTorch tutorials', url: 'https://pytorch.org/tutorials/' },
        ],
        estimate: '4-6 weeks',
        offerflowFeature: { label: 'Track applications', path: '/dashboard' },
      },
      {
        id: 'ml-interview',
        title: 'Interview prep: ML depth + coding',
        what: 'Expect coding rounds plus ML system design ("design a recommendation system") and deep dives on your own projects. Be ready to defend every choice you made.',
        resources: [
          { label: 'NeetCode practice', url: 'https://neetcode.io/practice' },
          { label: 'Exponent (now Aced)', url: 'https://www.tryexponent.com' },
        ],
        estimate: '4-8 weeks',
        offerflowFeature: { label: 'Prepare with the question bank', path: '/interviews' },
      },
      {
        id: 'ml-offer',
        title: 'Evaluate the offer',
        what: 'Ask about the team\'s data, compute, mentorship, and whether the role is modeling, engineering, or research. The mix varies hugely under the same title.',
        resources: [{ label: 'Levels.fyi compensation data', url: 'https://www.levels.fyi' }],
        estimate: '1-2 weeks',
        offerflowFeature: { label: 'Review your pipeline in analytics', path: '/analytics' },
      },
    ],
  },
  {
    id: 'security',
    title: 'Cybersecurity',
    track: 'security',
    description:
      'Networking and Linux foundations, hands-on labs, and a specialty — for security internships, SOC roles, and AppSec paths. Only practice on systems you own or labs built for it.',
    steps: [
      {
        id: 'sec-foundations',
        title: 'IT, networking & Linux foundations',
        what: 'How networks actually work (TCP/IP, DNS, HTTP), Linux command line fluency, and basic scripting in Python or Bash. Everything else builds on this.',
        resources: [
          { label: 'roadmap.sh: Cyber Security', url: 'https://roadmap.sh/cyber-security' },
          { label: 'TryHackMe learning paths', url: 'https://tryhackme.com' },
        ],
        estimate: '6-8 weeks',
        offerflowFeature: { label: 'Ask the assistant where to start', path: '/assistant' },
      },
      {
        id: 'sec-labs',
        title: 'Hands-on labs, legally',
        what: 'Learn by doing in purpose-built labs: guided rooms first, then harder boxes. Write up what you did — write-ups become portfolio evidence.',
        resources: [
          { label: 'TryHackMe', url: 'https://tryhackme.com' },
          { label: 'Hack The Box Academy', url: 'https://academy.hackthebox.com' },
          { label: 'picoCTF (beginner-friendly CTF)', url: 'https://picoctf.org' },
        ],
        estimate: '8-12 weeks, then ongoing',
        offerflowFeature: { label: 'Log prep sessions', path: '/interviews' },
      },
      {
        id: 'sec-web',
        title: 'Web security & the OWASP Top 10',
        what: 'Understand injection, broken access control, XSS, and SSRF by exploiting them in a lab, then learn the fixes. AppSec and bug bounty both start here.',
        resources: [
          { label: 'PortSwigger Web Security Academy (free)', url: 'https://portswigger.net/web-security' },
          { label: 'OWASP Top 10', url: 'https://owasp.org/www-project-top-ten/' },
        ],
        estimate: '6-8 weeks',
        offerflowFeature: { label: 'Discover security roles', path: '/discover' },
      },
      {
        id: 'sec-linux-wargames',
        title: 'Linux & command-line depth',
        what: 'Permissions, processes, logs, and shell tricks until the terminal feels like home. Defenders and attackers both live there.',
        resources: [{ label: 'OverTheWire wargames', url: 'https://overthewire.org/wargames/' }],
        estimate: '3-5 weeks',
        offerflowFeature: { label: 'Ask the assistant to quiz you', path: '/assistant' },
      },
      {
        id: 'sec-blue-team',
        title: 'Pick a direction: offense, defense, or GRC',
        what: 'SOC/blue team (detection, log analysis), red team/AppSec (breaking things), or governance/risk/compliance. Try each in labs before specializing.',
        resources: [
          { label: 'TryHackMe paths', url: 'https://tryhackme.com' },
          { label: 'roadmap.sh: Cyber Security', url: 'https://roadmap.sh/cyber-security' },
        ],
        estimate: '4-6 weeks',
        offerflowFeature: { label: 'Save contacts in your chosen niche', path: '/contacts' },
      },
      {
        id: 'sec-projects',
        title: 'Build defensive projects',
        what: 'A log-detection tool, a home lab, a small auth system done right — projects that show you can build securely, not only break things.',
        resources: [
          { label: 'OWASP projects', url: 'https://owasp.org/www-project-top-ten/' },
          { label: 'GitHub Skills', url: 'https://skills.github.com' },
        ],
        estimate: '6-8 weeks',
        offerflowFeature: { label: 'Feature projects on your resume', path: '/resumes' },
      },
      {
        id: 'sec-cert',
        title: 'Certification, if it helps your target roles',
        what: 'Security+ is the common entry-level signal for SOC/GRC roles. Check real postings first — some employers care, many care more about labs and projects.',
        resources: [
          { label: 'CompTIA Security+', url: 'https://www.comptia.org/certifications/security' },
        ],
        estimate: '6-10 weeks of study',
        offerflowFeature: { label: 'Track applications', path: '/dashboard' },
      },
      {
        id: 'sec-apply-interview',
        title: 'Apply and interview',
        what: 'Expect scenario questions ("a user clicked a phishing link — walk me through your response") and fundamentals. Your lab write-ups are your best stories.',
        resources: [{ label: 'TryHackMe', url: 'https://tryhackme.com' }],
        estimate: 'Ongoing, weekly batches',
        offerflowFeature: { label: 'Prepare with the question bank', path: '/interviews' },
      },
    ],
  },
  {
    id: 'product',
    title: 'Product Management',
    track: 'product',
    description:
      'Customer insight, metrics, and shipping with engineers — for APM programs, product internships, and technical students moving toward PM.',
    steps: [
      {
        id: 'pm-foundations',
        title: 'Learn what PMs actually do',
        what: 'Discovery, prioritization, roadmaps, and working with engineering/design/data. Read practitioners, not just frameworks.',
        resources: [
          { label: 'roadmap.sh: Product Manager', url: 'https://roadmap.sh/product-manager' },
          { label: 'Silicon Valley Product Group', url: 'https://www.svpg.com' },
          { label: 'Mind the Product', url: 'https://www.mindtheproduct.com' },
        ],
        estimate: '3-4 weeks',
        offerflowFeature: { label: 'Ask the assistant for a reading list', path: '/assistant' },
      },
      {
        id: 'pm-courses',
        title: 'A structured course (free tiers exist)',
        what: 'Take one structured course to get the vocabulary and artifacts (PRDs, roadmaps, metrics trees). Free articles and artifacts from Reforge and Product School go a long way.',
        resources: [
          { label: 'Product School', url: 'https://productschool.com' },
          { label: 'Reforge artifacts (free)', url: 'https://www.reforge.com/artifacts' },
        ],
        estimate: '4-8 weeks',
        offerflowFeature: { label: 'Log prep sessions', path: '/interviews' },
      },
      {
        id: 'pm-metrics',
        title: 'Metrics & analytics fluency',
        what: 'Funnels, retention, activation, and experiment basics. Learn enough SQL and analytics to answer your own questions instead of waiting on a dashboard.',
        resources: [
          { label: 'Kaggle Learn', url: 'https://www.kaggle.com/learn' },
          { label: "Lenny's Newsletter", url: 'https://www.lennysnewsletter.com' },
        ],
        estimate: '4-6 weeks',
        offerflowFeature: { label: 'See your own pipeline analytics', path: '/analytics' },
      },
      {
        id: 'pm-build',
        title: 'Build and ship something small',
        what: 'Nothing proves product sense like users. Ship a small product, talk to the people using it, and iterate in public. Technical PM candidates: build it yourself.',
        resources: [
          { label: 'The Odin Project (free)', url: 'https://www.theodinproject.com' },
          { label: 'Mind the Product', url: 'https://www.mindtheproduct.com' },
        ],
        estimate: '6-10 weeks',
        offerflowFeature: { label: 'Feature it on your resume', path: '/resumes' },
      },
      {
        id: 'pm-cases',
        title: 'Product cases & teardowns',
        what: 'Practice structured answers: clarify the goal, segment users, name pain points, propose solutions, pick metrics. Write teardowns of products you use.',
        resources: [
          { label: 'Exponent (now Aced) PM prep', url: 'https://www.tryexponent.com' },
          { label: "Lenny's Newsletter", url: 'https://www.lennysnewsletter.com' },
        ],
        estimate: '4-6 weeks',
        offerflowFeature: { label: 'Prepare with the question bank', path: '/interviews' },
      },
      {
        id: 'pm-network',
        title: 'Community & mentors',
        what: 'PM hiring runs heavily on referrals and community. Join product communities, attend talks, and find mentors who have done the APM loop.',
        resources: [
          { label: 'ADPList (free mentorship)', url: 'https://adplist.org' },
          { label: 'Mind the Product', url: 'https://www.mindtheproduct.com' },
        ],
        estimate: 'Ongoing',
        offerflowFeature: { label: 'Keep track of contacts', path: '/contacts' },
      },
      {
        id: 'pm-apply',
        title: 'Apply to APM & product internships',
        what: 'APM programs open on a fixed yearly cycle and fill fast. Track opening dates, tailor your story per company, and apply the week postings open.',
        resources: [
          { label: 'Handshake', url: 'https://joinhandshake.com' },
          { label: 'LinkedIn', url: 'https://www.linkedin.com' },
        ],
        estimate: 'Ongoing, seasonal cycles',
        offerflowFeature: { label: 'Track every application', path: '/dashboard' },
      },
      {
        id: 'pm-offer',
        title: 'Evaluate the offer',
        what: 'Ask about the team, the product surface you would own, mentorship, and how APMs rotate. Early scope and a strong manager matter more than brand alone.',
        resources: [{ label: 'Levels.fyi compensation data', url: 'https://www.levels.fyi' }],
        estimate: '1-2 weeks',
        offerflowFeature: { label: 'Review your pipeline in analytics', path: '/analytics' },
      },
    ],
  },
  {
    id: 'f1-visa',
    title: 'F-1 Visa to Work Authorization',
    track: 'f1-visa',
    description:
      'The long path from student status to long-term work authorization: CPT for internships, OPT after graduation, STEM OPT, H-1B, and eventually a green card. Plan dates early — most steps have fixed windows.',
    note: 'General information only, not immigration advice. Your school\'s DSO (Designated School Official) and, for employer-sponsored steps, an immigration attorney are the authorities for your case. Track dates, not documents: keep expiry and deadline dates in your calendar, and never share passport numbers, SEVIS IDs, or document photos with apps or strangers.',
    steps: [
      {
        id: 'f1-status',
        title: 'Protect your F-1 status first',
        what: 'Stay enrolled full-time, keep your I-20 and passport valid, report address changes, and never work off-campus without authorization. Status mistakes are the hardest to fix.',
        resources: [
          { label: 'Study in the States: Students', url: 'https://studyinthestates.dhs.gov/students' },
          {
            label: 'USCIS: Students and Exchange Visitors',
            url: 'https://www.uscis.gov/working-in-the-united-states/students-and-exchange-visitors',
          },
        ],
        estimate: 'Ongoing, every term',
        offerflowFeature: { label: 'Keep deadline dates on your dashboard', path: '/dashboard' },
      },
      {
        id: 'f1-cpt',
        title: 'CPT for internships',
        what: 'Curricular Practical Training lets you intern when the work is tied to your program. Your DSO authorizes it on your I-20 before you start — never start first and ask later. Full-time CPT for 12+ months can affect OPT eligibility, so ask your DSO.',
        resources: [
          {
            label: 'Study in the States: F-1 CPT',
            url: 'https://studyinthestates.dhs.gov/sevis-help-hub/student-records/fm-student-employment/f-1-curricular-practical-training-cpt',
          },
          { label: 'ICE SEVP: Practical Training', url: 'https://www.ice.gov/sevis/practical-training' },
        ],
        estimate: 'Apply weeks before the start date',
        offerflowFeature: { label: 'Track internship applications', path: '/dashboard' },
      },
      {
        id: 'f1-opt',
        title: 'OPT after graduation',
        what: 'Optional Practical Training gives up to 12 months of work authorization in your field. You apply to USCIS with a DSO recommendation inside a fixed window around graduation — missing the window can lose the benefit entirely.',
        resources: [
          {
            label: 'USCIS: Students and Exchange Visitors',
            url: 'https://www.uscis.gov/working-in-the-united-states/students-and-exchange-visitors',
          },
          { label: 'ICE SEVP: Practical Training', url: 'https://www.ice.gov/sevis/practical-training' },
        ],
        estimate: 'File in the window your DSO gives you',
        offerflowFeature: { label: 'Watch application deadlines', path: '/dashboard' },
      },
      {
        id: 'f1-stem-opt',
        title: 'STEM OPT extension (+24 months)',
        what: 'If your degree is on the STEM designated list and your employer is in E-Verify, you may qualify for a 24-month extension. It needs a training plan (Form I-983) with your employer and DSO recommendation, filed before your OPT ends.',
        resources: [
          {
            label: 'USCIS: STEM OPT extension',
            url: 'https://www.uscis.gov/working-in-the-united-states/students-and-exchange-visitors/optional-practical-training-extension-for-stem-students-stem-opt',
          },
        ],
        estimate: 'Prepare months before OPT ends',
        offerflowFeature: { label: 'Keep employer contacts organized', path: '/contacts' },
      },
      {
        id: 'f1-sponsorship-search',
        title: 'Target employers who sponsor',
        what: 'Screen postings for citizenship or "no sponsorship" language before investing hours. When sponsorship is unstated, it is reasonable to apply and answer work-authorization questions truthfully.',
        resources: [{ label: 'Interstride (international student careers)', url: 'https://www.interstride.com' }],
        estimate: 'Ongoing during job search',
        offerflowFeature: { label: 'Discover roles and track them', path: '/discover' },
      },
      {
        id: 'f1-h1b',
        title: 'H-1B: employer-sponsored specialty occupation',
        what: 'Your employer registers you in the annual H-1B cap lottery (typically in March) and files the petition if selected. It is employer-driven — you cannot file it yourself — so sponsorship willingness is a key offer question.',
        resources: [
          {
            label: 'USCIS: H-1B Specialty Occupations',
            url: 'https://www.uscis.gov/working-in-the-united-states/h-1b-specialty-occupations',
          },
        ],
        estimate: 'Annual lottery cycle',
        offerflowFeature: { label: 'Review your pipeline in analytics', path: '/analytics' },
      },
      {
        id: 'f1-green-card',
        title: 'Employment-based green card',
        what: 'Long-term, many people move from H-1B to a green card through employer sponsorship (often PERM labor certification, then I-140, then adjustment of status). Timelines vary a lot by category and country of birth.',
        resources: [
          {
            label: 'USCIS: Green Card for Employment-Based Immigrants',
            url: 'https://www.uscis.gov/green-card/green-card-eligibility/green-card-for-employment-based-immigrants',
          },
        ],
        estimate: 'Multi-year process',
        offerflowFeature: { label: 'Keep your history in one place', path: '/history' },
      },
      {
        id: 'f1-dates-not-documents',
        title: 'Dates, not documents',
        what: 'Keep a private calendar of expiry and filing dates (I-20 program end, OPT/STEM OPT end, passport expiry). Never upload passport numbers, SEVIS IDs, or document photos to apps that do not strictly need them, and confirm anything status-related with your DSO.',
        resources: [{ label: 'Study in the States', url: 'https://studyinthestates.dhs.gov' }],
        estimate: 'Set up once, review each term',
        offerflowFeature: { label: 'Keep key dates on your dashboard', path: '/dashboard' },
      },
    ],
  },
]

const VERIFY = 'Verify current dates and eligibility at the source — cycles change each year.'

export const PROGRAMS: EcosystemProgram[] = [
  {
    id: 'codepath',
    name: 'CodePath',
    url: 'https://www.codepath.org',
    whatItOffers:
      'Free, cohort-based technical courses (interview prep, web/mobile development, cybersecurity, AI) plus mentorship and employer events for college students.',
    whoFor: 'College students, especially first-generation and underrepresented students in tech.',
    tracks: ['swe', 'security', 'ml-ai', 'data-science'],
    identities: ['First-generation', 'Underrepresented in tech', 'All students'],
    deadlineNote: `Courses run in seasonal cohorts; ${VERIFY}`,
    mentorship: true,
  },
  {
    id: 'colorstack',
    name: 'ColorStack',
    url: 'https://www.colorstack.org',
    whatItOffers:
      'Community, mentorship, internship/job matching support, and events for Black and Latinx computer science students, including campus chapters.',
    whoFor: 'Black and Latinx undergraduate CS students.',
    tracks: ['swe', 'data-science', 'ml-ai', 'product'],
    identities: ['Black', 'Latinx'],
    deadlineNote: `Membership and events are rolling; ${VERIFY}`,
    mentorship: true,
  },
  {
    id: 'nsbe',
    name: 'NSBE (National Society of Black Engineers)',
    url: 'https://nsbe.org',
    whatItOffers:
      'Chapters, an annual convention with a large career fair, scholarships, and professional development for Black engineering students and professionals.',
    whoFor: 'Black engineering and CS students.',
    tracks: ['swe', 'data-science', 'ml-ai', 'security', 'product'],
    identities: ['Black'],
    deadlineNote: `Annual convention and scholarships recur yearly; ${VERIFY}`,
    mentorship: true,
  },
  {
    id: 'shpe',
    name: 'SHPE (Society of Hispanic Professional Engineers)',
    url: 'https://shpe.org',
    whatItOffers:
      'Chapters, a national convention with career fair, scholarships, and mentorship for Hispanic/Latinx STEM students and professionals.',
    whoFor: 'Hispanic/Latinx STEM students.',
    tracks: ['swe', 'data-science', 'ml-ai', 'security', 'product'],
    identities: ['Hispanic/Latinx'],
    deadlineNote: `Annual convention and scholarships recur yearly; ${VERIFY}`,
    mentorship: true,
  },
  {
    id: 'rewriting-the-code',
    name: 'Rewriting the Code',
    url: 'https://rewritingthecode.org',
    whatItOffers:
      'Community, mentorship, internship and job connections, and events for women in tech, from students through early career.',
    whoFor: 'Women in computing, students and early-career professionals.',
    tracks: ['swe', 'data-science', 'ml-ai', 'product', 'security'],
    identities: ['Women'],
    deadlineNote: `Programs and events run through the year; ${VERIFY}`,
    mentorship: true,
  },
  {
    id: 'mlh',
    name: 'Major League Hacking (MLH)',
    url: 'https://mlh.io',
    whatItOffers:
      'Student hackathons worldwide, a fellowship program, and community events — a fast way to build portfolio projects with teammates.',
    whoFor: 'Students of all levels who want to build and ship projects.',
    tracks: ['swe', 'ml-ai', 'data-science'],
    identities: ['All students'],
    deadlineNote: `Hackathons run year-round; fellowship cohorts are seasonal; ${VERIFY}`,
    mentorship: true,
  },
  {
    id: 'out-in-tech',
    name: 'Out in Tech',
    url: 'https://outintech.com',
    whatItOffers:
      'Community, mentorship programs, and events connecting LGBTQ+ tech professionals and students with employers.',
    whoFor: 'LGBTQ+ students and professionals in tech.',
    tracks: ['swe', 'data-science', 'product', 'ml-ai'],
    identities: ['LGBTQ+'],
    deadlineNote: `Mentorship cohorts and events are seasonal; ${VERIFY}`,
    mentorship: true,
  },
  {
    id: 'anitab',
    name: 'AnitaB.org',
    url: 'https://anitab.org',
    whatItOffers:
      'Programs, scholarships, and community advancing women and non-binary people in technology, including student-focused offerings.',
    whoFor: 'Women and non-binary people in tech, including students.',
    tracks: ['swe', 'data-science', 'ml-ai', 'product', 'security'],
    identities: ['Women', 'Non-binary'],
    deadlineNote: `Scholarships and programs recur yearly; ${VERIFY}`,
    mentorship: true,
  },
  {
    id: 'grace-hopper',
    name: 'Grace Hopper Celebration',
    url: 'https://ghc.anitab.org',
    whatItOffers:
      'The large annual conference (by AnitaB.org) for women and non-binary technologists, with a major career fair and scholarship opportunities for students.',
    whoFor: 'Women and non-binary students and professionals in computing.',
    tracks: ['swe', 'data-science', 'ml-ai', 'product', 'security'],
    identities: ['Women', 'Non-binary'],
    deadlineNote: `Annual conference, typically in the fall; scholarship windows open earlier; ${VERIFY}`,
    mentorship: false,
  },
  {
    id: 'afrotech',
    name: 'AfroTech',
    url: 'https://afrotech.com',
    whatItOffers:
      'Annual conference and media platform for Black professionals in tech, with recruiting, talks, and a large student presence.',
    whoFor: 'Black students and professionals in tech.',
    tracks: ['swe', 'data-science', 'product', 'ml-ai'],
    identities: ['Black'],
    deadlineNote: `Annual conference, typically in the fall; ${VERIFY}`,
    mentorship: false,
  },
  {
    id: 'linkedin',
    name: 'LinkedIn',
    url: 'https://www.linkedin.com',
    whatItOffers:
      'Professional profile, job/internship search, recruiter outreach, and posts from early-career recruiters announcing openings.',
    whoFor: 'All students and professionals building a career presence.',
    tracks: ['swe', 'data-science', 'ml-ai', 'security', 'product', 'f1-visa'],
    identities: ['All students'],
    deadlineNote: `Always open; ${VERIFY}`,
    mentorship: false,
  },
  {
    id: 'handshake',
    name: 'Handshake',
    url: 'https://joinhandshake.com',
    whatItOffers:
      'College-focused job and internship platform connected to university career centers, with employer events and messaging.',
    whoFor: 'College students and recent graduates.',
    tracks: ['swe', 'data-science', 'ml-ai', 'security', 'product'],
    identities: ['All students'],
    deadlineNote: `Always open; posting cycles are seasonal; ${VERIFY}`,
    mentorship: false,
  },
  {
    id: 'interstride',
    name: 'Interstride',
    url: 'https://www.interstride.com',
    whatItOffers:
      'Career platform for international students: employer sponsorship data, job search, and immigration-related career guidance resources.',
    whoFor: 'International students (including F-1) job searching in the US.',
    tracks: ['swe', 'data-science', 'ml-ai', 'security', 'product', 'f1-visa'],
    identities: ['International students'],
    deadlineNote: `Always open; ${VERIFY}`,
    mentorship: false,
  },
  {
    id: 'adplist',
    name: 'ADPList',
    url: 'https://adplist.org',
    whatItOffers:
      'Free 1:1 mentorship sessions with practitioners across product, design, engineering, and data — book a session, bring specific questions.',
    whoFor: 'Students and early-career professionals seeking mentors.',
    tracks: ['product', 'swe', 'data-science', 'ml-ai'],
    identities: ['All students'],
    deadlineNote: `Always open; mentor availability varies; ${VERIFY}`,
    mentorship: true,
  },
  {
    id: 'mentorcruise',
    name: 'MentorCruise',
    url: 'https://mentorcruise.com',
    whatItOffers:
      'Paid long-term mentorship matching with vetted mentors in engineering, data, ML, and product, with structured plans and check-ins.',
    whoFor: 'Students and professionals who want an ongoing paid mentor.',
    tracks: ['swe', 'data-science', 'ml-ai', 'product', 'security'],
    identities: ['All students'],
    deadlineNote: `Always open; pricing and mentor availability vary; ${VERIFY}`,
    mentorship: true,
  },
]
