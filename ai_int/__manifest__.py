{
    'name': 'AI Business Intelligence',
    'version': '18.0.1.0.0',
    'category': 'Tools',
    'summary': 'AI-powered business analytics across HR, Projects, CRM, Sales',
    'description': """
        AI Business Intelligence Module
        ================================
        - Query your business data using natural language
        - Analyze HR, Projects, Tasks, CRM, Sales data
        - Get AI-powered insights with date range filtering
        - Powered by free AI tools (Groq/Llama)
    """,
    'author': 'Your Company',
    'website': 'https://www.yourcompany.com',
    'depends': [
        'base',
        'mail',
        'hr',
        'project',
        'hr_holidays',
        'hr_attendance',
        'crm',
        'sale',
        'account',
    ],
    'data': [
        'security/ir.model.access.csv',
        'views/ai_query_views.xml',
        'views/menu_views.xml',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
    'license': 'LGPL-3',
}