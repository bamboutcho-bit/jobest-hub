"""Skills and job-title words for professions beyond software, so CVs from any field parse well.

Each domain lists skills as they appear in CVs (lower case, English and French). The CV parser
matches them like the tech taxonomy, and the domain with the most weight becomes the profile's domain.
"""
from __future__ import annotations

DOMAIN_TAXONOMY: dict[str, list[str]] = {
    "marketing": [
        "digital marketing", "marketing digital", "seo", "sem", "google ads", "facebook ads", "meta ads",
        "social media", "réseaux sociaux", "community management", "content marketing", "copywriting",
        "email marketing", "marketing automation", "hubspot", "mailchimp", "google analytics", "branding",
        "brand management", "market research", "étude de marché", "growth marketing", "influencer marketing",
        "public relations", "relations presse", "event management", "événementiel", "product marketing",
        "crm", "salesforce", "canva", "wordpress", "e-commerce", "shopify",
    ],
    "finance_accounting": [
        "accounting", "comptabilité", "financial analysis", "analyse financière", "financial modeling",
        "financial modelling", "budgeting", "forecasting", "budget", "audit", "internal audit", "ifrs",
        "gaap", "consolidation", "tax", "fiscalité", "payroll", "paie", "accounts payable",
        "accounts receivable", "reconciliation", "rapprochement bancaire", "treasury", "trésorerie",
        "contrôle de gestion", "management control", "cost accounting", "sage", "quickbooks", "sap fi",
        "sap", "erp", "excel", "vba", "power bi", "bloomberg", "risk management", "gestion des risques",
        "credit analysis", "valuation", "corporate finance", "compliance", "aml", "kyc",
    ],
    "sales": [
        "b2b sales", "b2c sales", "business development", "développement commercial", "prospection",
        "prospecting", "lead generation", "cold calling", "negotiation", "négociation", "account management",
        "key account management", "gestion de portefeuille", "customer relationship", "relation client",
        "sales strategy", "pipeline management", "closing", "upselling", "retail", "merchandising",
        "salesforce", "crm", "pricing", "tender", "appels d'offres",
    ],
    "human_resources": [
        "recruitment", "recrutement", "talent acquisition", "sourcing", "onboarding", "employee relations",
        "labor law", "droit du travail", "droit social", "payroll", "paie", "hris", "workday", "sirh",
        "performance management", "training and development", "compensation and benefits",
        "gpec", "gestion des talents", "talent management", "employer branding", "hr administration",
        "administration du personnel",
    ],
    "design_creative": [
        "figma", "adobe xd", "sketch", "photoshop", "adobe photoshop", "illustrator", "adobe illustrator",
        "indesign", "after effects", "premiere pro", "final cut", "ui design", "ux design", "ux research",
        "user research", "wireframing", "prototyping", "graphic design", "design graphique", "typography",
        "motion design", "video editing", "montage vidéo", "photography", "3d modeling", "blender",
        "brand identity", "illustration", "design system",
    ],
    "engineering_industry": [
        "autocad", "solidworks", "catia", "revit", "matlab", "simulink", "plc", "automation", "automatisme",
        "lean manufacturing", "lean", "six sigma", "kaizen", "5s", "quality control", "contrôle qualité",
        "quality assurance", "iso 9001", "iso 14001", "hse", "qhse", "maintenance", "preventive maintenance",
        "hvac", "electrical design", "génie civil", "civil engineering", "structural analysis",
        "project engineering", "production planning", "process improvement", "amdec", "fmea", "bim",
        "construction management", "site supervision", "suivi de chantier", "métré", "topography",
    ],
    "healthcare": [
        "patient care", "soins infirmiers", "nursing", "clinical research", "recherche clinique",
        "pharmacovigilance", "good clinical practice", "gcp", "medical devices", "dispositifs médicaux",
        "regulatory affairs", "affaires réglementaires", "pharmacy", "pharmacie", "laboratory",
        "laboratoire", "first aid", "public health", "santé publique", "medical coding", "radiology",
        "physiotherapy", "kinésithérapie", "nutrition", "emergency care",
    ],
    "project_management": [
        "project management", "gestion de projet", "pmp", "prince2", "ms project", "jira", "agile",
        "scrum", "stakeholder management", "risk assessment", "planning", "change management",
        "conduite du changement", "pmo", "budget management", "process mapping", "kpi", "reporting",
    ],
    "supply_chain": [
        "supply chain", "logistics", "logistique", "procurement", "achats", "purchasing", "sourcing",
        "inventory management", "gestion des stocks", "warehouse management", "wms", "transport",
        "incoterms", "import export", "customs", "douane", "demand planning", "s&op", "fleet management",
        "distribution", "sap mm",
    ],
    "legal": [
        "contract law", "droit des contrats", "corporate law", "droit des affaires", "legal research",
        "litigation", "contentieux", "compliance", "gdpr", "rgpd", "intellectual property",
        "propriété intellectuelle", "legal drafting", "rédaction juridique", "due diligence",
        "regulatory compliance", "labor law", "droit du travail", "mergers and acquisitions",
    ],
    "education": [
        "teaching", "enseignement", "curriculum development", "lesson planning", "classroom management",
        "e-learning", "instructional design", "tutoring", "pédagogie", "pedagogy", "training delivery",
        "moodle", "special education", "fle",
    ],
    "customer_service": [
        "customer service", "service client", "customer support", "support client", "call center",
        "centre d'appels", "zendesk", "freshdesk", "complaint handling", "gestion des réclamations",
        "customer satisfaction", "ticketing", "live chat", "help desk", "front office", "reception",
        "accueil",
    ],
    "hospitality_tourism": [
        "hospitality", "hôtellerie", "restauration", "food and beverage", "front desk", "housekeeping",
        "tourism", "tourisme", "travel booking", "revenue management", "opera pms", "event planning",
        "guest relations",
    ],
    "office_admin": [
        "microsoft office", "ms office", "microsoft word", "ms word", "powerpoint", "outlook", "google workspace",
        "data entry", "saisie", "administrative support", "assistanat", "office management",
        "scheduling", "secrétariat", "document management", "archivage", "minute taking",
    ],
}

DOMAIN_LABELS = {
    "tech": "Software & IT", "marketing": "Marketing & Communication", "finance_accounting": "Finance & Accounting",
    "sales": "Sales & Business Development", "human_resources": "Human Resources", "design_creative": "Design & Creative",
    "engineering_industry": "Engineering & Industry", "healthcare": "Healthcare & Life Sciences",
    "project_management": "Project Management", "supply_chain": "Supply Chain & Logistics", "legal": "Legal",
    "education": "Education & Training", "customer_service": "Customer Service",
    "hospitality_tourism": "Hospitality & Tourism", "office_admin": "Administration & Office",
}

# Domains whose skills say little about the profession on their own (everyone uses Excel or Jira).
SUPPORTING_DOMAINS = {"office_admin", "project_management"}

# Words that make a line a job title, beyond software roles (English + French).
ROLE_WORDS_GENERAL = (
    "accountant", "comptable", "auditor", "auditeur", "controller", "contrôleur", "analyst", "analyste",
    "nurse", "infirmier", "infirmière", "doctor", "médecin", "pharmacist", "pharmacien", "teacher",
    "enseignant", "professeur", "trainer", "formateur", "recruiter", "recruteur", "marketing", "sales",
    "commercial", "commerciale", "assistant", "assistante", "coordinator", "coordinateur", "coordinatrice",
    "officer", "executive", "director", "directeur", "directrice", "buyer", "acheteur", "acheteuse",
    "lawyer", "avocat", "juriste", "legal", "paralegal", "responsable", "chargé", "chargée", "gestionnaire",
    "conseiller", "conseillère", "advisor", "adviser", "representative", "agent", "supervisor",
    "superviseur", "planner", "planificateur", "logisticien", "receptionist", "réceptionniste",
    "secretary", "secrétaire", "technicien", "technicienne", "chef", "copywriter", "rédacteur",
    "rédactrice", "photographer", "photographe", "graphiste", "illustrator", "architecte", "associate",
    "account", "hr", "rh", "talent", "community manager", "business developer", "customer success",
    "operations", "opérations", "physiotherapist", "kinésithérapeute", "pharmacienne", "midwife",
    "sage-femme", "caregiver", "aide-soignant", "cashier", "caissier", "waiter", "serveur", "cook",
    "cuisinier", "driver", "chauffeur", "electrician", "électricien", "mechanic", "mécanicien",
)
