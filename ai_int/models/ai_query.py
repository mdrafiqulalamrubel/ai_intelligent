from odoo import models, fields, api
import requests
import json
from datetime import datetime, timedelta

class AIQuery(models.Model):
    _name = 'ai.query'
    _description = 'AI Query'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc'

    name = fields.Char(string='Query', required=True)
    question = fields.Text(string='Question', required=True)
    answer = fields.Text(string='AI Answer', readonly=True)
    date_from = fields.Date(string='Date From')
    date_to = fields.Date(string='Date To')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('processing', 'Processing'),
        ('done', 'Done'),
        ('error', 'Error')
    ], default='draft', string='Status', tracking=True)
    error_message = fields.Text(string='Error Message', readonly=True)
    
    # AI Configuration
    ai_provider = fields.Selection([
        ('groq', 'Groq (Free)'),
        ('huggingface', 'HuggingFace (Free)'),
    ], default='groq', string='AI Provider', required=True)
    
    api_key = fields.Char(string='API Key', help='Your Groq or HuggingFace API key')
    
    # Enhanced options
    include_text_data = fields.Boolean(string='Include Text Data', default=True, 
                                       help='Include descriptions, notes, and other text fields')
    compare_external = fields.Boolean(string='Compare with External Data', default=False,
                                     help='Search web for industry benchmarks and comparisons')
    analysis_depth = fields.Selection([
        ('basic', 'Basic - Numbers only'),
        ('standard', 'Standard - Numbers + Key text'),
        ('deep', 'Deep - Full analysis with external data')
    ], default='standard', string='Analysis Depth')

    def _get_groq_api_key(self):
        """Get Groq API key from system parameters or query"""
        IrConfigParameter = self.env['ir.config_parameter'].sudo()
        api_key = IrConfigParameter.get_param('ai_query.groq_api_key', default='')
        return api_key or self.api_key

    def _search_external_data(self, query_context):
        """Search web for external benchmarks and industry data"""
        try:
            # Use a simple web search to get industry benchmarks
            search_query = f"industry benchmarks {query_context}"
            url = f"https://api.duckduckgo.com/?q={search_query}&format=json"
            
            response = requests.get(url, timeout=10)
            if response.status_code == 200:
                data = response.json()
                return {
                    'source': 'DuckDuckGo Search',
                    'results': data.get('AbstractText', 'No external data found'),
                    'related': [t.get('Text', '') for t in data.get('RelatedTopics', [])[:3]]
                }
        except Exception as e:
            return {'error': f'External search failed: {str(e)}'}
        
        return {'note': 'External comparison disabled'}

    def _get_data_context(self):
        """Gather comprehensive Odoo data including text and numerical data"""
        date_from = self.date_from or (fields.Date.today() - timedelta(days=30))
        date_to = self.date_to or fields.Date.today()
        
        domain = [('create_date', '>=', date_from), ('create_date', '<=', date_to)]
        
        context_data = {
            'analysis_period': {
                'from': str(date_from),
                'to': str(date_to),
                'days': (date_to - date_from).days
            }
        }
        
        # HR Employees - Enhanced with text data
        try:
            employees = self.env['hr.employee'].search([])
            context_data['hr_employees'] = {
                'total': len(employees),
                'active': len(employees.filtered(lambda e: e.active)),
                'inactive': len(employees.filtered(lambda e: not e.active)),
                'departments': {},
                'job_positions': {}
            }
            
            # Department breakdown
            for dept in employees.mapped('department_id'):
                if dept:
                    dept_employees = employees.filtered(lambda e: e.department_id == dept)
                    context_data['hr_employees']['departments'][dept.name] = {
                        'count': len(dept_employees),
                        'manager': dept.manager_id.name if dept.manager_id else 'None'
                    }
            
            # Job position breakdown
            for job in employees.mapped('job_id'):
                if job:
                    job_employees = employees.filtered(lambda e: e.job_id == job)
                    context_data['hr_employees']['job_positions'][job.name] = len(job_employees)
            
            # Include text data if requested
            if self.include_text_data:
                recent_employees = employees.sorted('create_date', reverse=True)[:5]
                context_data['hr_employees']['recent_hires'] = [
                    {
                        'name': emp.name,
                        'position': emp.job_id.name if emp.job_id else 'N/A',
                        'department': emp.department_id.name if emp.department_id else 'N/A',
                        'hired_date': str(emp.create_date.date()) if emp.create_date else 'N/A'
                    }
                    for emp in recent_employees
                ]
                
        except Exception as e:
            context_data['hr_employees'] = {'error': str(e)}
        
        # Projects and Tasks - Enhanced
        try:
            projects = self.env['project.project'].search([])
            tasks = self.env['project.task'].search(domain)
            subtasks = tasks.filtered(lambda t: t.parent_id)
            
            context_data['projects'] = {
                'total_projects': len(projects),
                'total_tasks': len(tasks),
                'total_subtasks': len(subtasks),
                'completed_tasks': len(tasks.filtered(lambda t: t.stage_id.fold if hasattr(t.stage_id, 'fold') else False)),
                'in_progress': len(tasks.filtered(lambda t: not t.stage_id.fold if hasattr(t.stage_id, 'fold') else True)),
                'high_priority': len(tasks.filtered(lambda t: t.priority == '1')),
                'project_breakdown': {}
            }
            
            # Project-wise breakdown
            for project in projects:
                project_tasks = tasks.filtered(lambda t: t.project_id == project)
                if project_tasks:
                    context_data['projects']['project_breakdown'][project.name] = {
                        'tasks': len(project_tasks),
                        'completed': len(project_tasks.filtered(lambda t: t.stage_id.fold if hasattr(t.stage_id, 'fold') else False)),
                        'team_size': len(project.member_ids) if hasattr(project, 'member_ids') else 0
                    }
            
            # Include text data
            if self.include_text_data:
                recent_tasks = tasks.sorted('create_date', reverse=True)[:10]
                context_data['projects']['recent_tasks'] = [
                    {
                        'name': task.name,
                        'project': task.project_id.name if task.project_id else 'N/A',
                        'assigned_to': task.user_ids[0].name if task.user_ids else 'Unassigned',
                        'priority': dict(task._fields['priority'].selection).get(task.priority, 'Normal') if hasattr(task, 'priority') else 'N/A',
                        'description': (task.description[:100] + '...') if task.description and len(task.description) > 100 else task.description or 'No description'
                    }
                    for task in recent_tasks
                ]
                
        except Exception as e:
            context_data['projects'] = {'error': str(e)}
        
        # Time Off - Enhanced
        try:
            leaves = self.env['hr.leave'].search(domain)
            context_data['time_off'] = {
                'total_requests': len(leaves),
                'approved': len(leaves.filtered(lambda l: l.state == 'validate')),
                'pending': len(leaves.filtered(lambda l: l.state == 'confirm')),
                'refused': len(leaves.filtered(lambda l: l.state == 'refuse')),
                'total_days': sum(leaves.mapped('number_of_days')),
                'by_type': {}
            }
            
            # Leave type breakdown
            for leave_type in leaves.mapped('holiday_status_id'):
                if leave_type:
                    type_leaves = leaves.filtered(lambda l: l.holiday_status_id == leave_type)
                    context_data['time_off']['by_type'][leave_type.name] = {
                        'requests': len(type_leaves),
                        'days': sum(type_leaves.mapped('number_of_days'))
                    }
            
            if self.include_text_data:
                recent_leaves = leaves.sorted('create_date', reverse=True)[:5]
                context_data['time_off']['recent_requests'] = [
                    {
                        'employee': leave.employee_id.name,
                        'type': leave.holiday_status_id.name,
                        'days': leave.number_of_days,
                        'status': leave.state,
                        'reason': (leave.name[:100] + '...') if leave.name and len(leave.name) > 100 else leave.name or 'No reason'
                    }
                    for leave in recent_leaves
                ]
                
        except Exception as e:
            context_data['time_off'] = {'error': str(e)}
        
        # Attendance - Enhanced
        try:
            attendances = self.env['hr.attendance'].search(domain)
            context_data['attendance'] = {
                'total_records': len(attendances),
                'unique_employees': len(set(attendances.mapped('employee_id.id'))),
                'total_hours': sum(attendances.mapped('worked_hours')),
                'average_hours_per_day': sum(attendances.mapped('worked_hours')) / len(attendances) if attendances else 0,
                'by_employee': {}
            }
            
            # Top working employees
            for emp in attendances.mapped('employee_id')[:10]:
                emp_attendance = attendances.filtered(lambda a: a.employee_id == emp)
                context_data['attendance']['by_employee'][emp.name] = {
                    'total_hours': sum(emp_attendance.mapped('worked_hours')),
                    'days_present': len(emp_attendance)
                }
                
        except Exception as e:
            context_data['attendance'] = {'error': str(e)}
        
        # CRM - Enhanced with text
        try:
            leads = self.env['crm.lead'].search(domain)
            context_data['crm'] = {
                'total_leads': len(leads),
                'opportunities': len(leads.filtered(lambda l: l.type == 'opportunity')),
                'leads': len(leads.filtered(lambda l: l.type == 'lead')),
                'won': len(leads.filtered(lambda l: l.probability == 100)),
                'lost': len(leads.filtered(lambda l: l.probability == 0 and l.active == False)),
                'expected_revenue': sum(leads.mapped('expected_revenue')),
                'probability_avg': sum(leads.mapped('probability')) / len(leads) if leads else 0,
                'by_stage': {},
                'by_source': {}
            }
            
            # Stage breakdown
            for stage in leads.mapped('stage_id'):
                if stage:
                    stage_leads = leads.filtered(lambda l: l.stage_id == stage)
                    context_data['crm']['by_stage'][stage.name] = {
                        'count': len(stage_leads),
                        'revenue': sum(stage_leads.mapped('expected_revenue'))
                    }
            
            # Source breakdown
            for source in leads.mapped('source_id'):
                if source:
                    source_leads = leads.filtered(lambda l: l.source_id == source)
                    context_data['crm']['by_source'][source.name] = len(source_leads)
            
            if self.include_text_data:
                high_value_leads = leads.sorted('expected_revenue', reverse=True)[:5]
                context_data['crm']['high_value_opportunities'] = [
                    {
                        'name': lead.name,
                        'partner': lead.partner_id.name if lead.partner_id else 'N/A',
                        'expected_revenue': lead.expected_revenue,
                        'probability': f"{lead.probability}%",
                        'stage': lead.stage_id.name if lead.stage_id else 'N/A',
                        'description': (lead.description[:100] + '...') if lead.description and len(lead.description) > 100 else lead.description or 'No description'
                    }
                    for lead in high_value_leads
                ]
                
        except Exception as e:
            context_data['crm'] = {'error': str(e)}
        
        # Sales Orders - Enhanced
        try:
            sales = self.env['sale.order'].search(domain)
            context_data['sales'] = {
                'total_orders': len(sales),
                'confirmed': len(sales.filtered(lambda s: s.state in ['sale', 'done'])),
                'quotations': len(sales.filtered(lambda s: s.state == 'draft')),
                'cancelled': len(sales.filtered(lambda s: s.state == 'cancel')),
                'total_amount': sum(sales.mapped('amount_total')),
                'average_order': sum(sales.mapped('amount_total')) / len(sales) if sales else 0,
                'by_customer': {},
                'by_salesperson': {}
            }
            
            # Top customers
            for partner in sales.mapped('partner_id')[:10]:
                partner_sales = sales.filtered(lambda s: s.partner_id == partner)
                context_data['sales']['by_customer'][partner.name] = {
                    'orders': len(partner_sales),
                    'total': sum(partner_sales.mapped('amount_total'))
                }
            
            # Salesperson performance
            for user in sales.mapped('user_id'):
                if user:
                    user_sales = sales.filtered(lambda s: s.user_id == user)
                    context_data['sales']['by_salesperson'][user.name] = {
                        'orders': len(user_sales),
                        'total': sum(user_sales.mapped('amount_total'))
                    }
            
            if self.include_text_data:
                recent_orders = sales.sorted('create_date', reverse=True)[:5]
                context_data['sales']['recent_orders'] = [
                    {
                        'name': order.name,
                        'customer': order.partner_id.name,
                        'amount': order.amount_total,
                        'status': order.state,
                        'salesperson': order.user_id.name if order.user_id else 'N/A',
                        'products': len(order.order_line)
                    }
                    for order in recent_orders
                ]
                
        except Exception as e:
            context_data['sales'] = {'error': str(e)}
        
        # Invoices - Enhanced
        try:
            invoices = self.env['account.move'].search(domain + [('move_type', '=', 'out_invoice')])
            context_data['invoices'] = {
                'total_invoices': len(invoices),
                'draft': len(invoices.filtered(lambda i: i.state == 'draft')),
                'posted': len(invoices.filtered(lambda i: i.state == 'posted')),
                'paid': len(invoices.filtered(lambda i: i.payment_state == 'paid')),
                'partial': len(invoices.filtered(lambda i: i.payment_state == 'partial')),
                'not_paid': len(invoices.filtered(lambda i: i.payment_state == 'not_paid')),
                'total_amount': sum(invoices.mapped('amount_total')),
                'outstanding': sum(invoices.filtered(lambda i: i.payment_state != 'paid').mapped('amount_residual')),
                'average_invoice': sum(invoices.mapped('amount_total')) / len(invoices) if invoices else 0,
                'by_customer': {}
            }
            
            # Top customers by invoice amount
            for partner in invoices.mapped('partner_id')[:10]:
                partner_invoices = invoices.filtered(lambda i: i.partner_id == partner)
                context_data['invoices']['by_customer'][partner.name] = {
                    'count': len(partner_invoices),
                    'total': sum(partner_invoices.mapped('amount_total')),
                    'outstanding': sum(partner_invoices.filtered(lambda i: i.payment_state != 'paid').mapped('amount_residual'))
                }
            
            if self.include_text_data:
                overdue_invoices = invoices.filtered(
                    lambda i: i.payment_state == 'not_paid' and i.invoice_date_due and i.invoice_date_due < fields.Date.today()
                )
                if overdue_invoices:
                    context_data['invoices']['overdue'] = [
                        {
                            'number': inv.name,
                            'customer': inv.partner_id.name,
                            'amount': inv.amount_total,
                            'outstanding': inv.amount_residual,
                            'due_date': str(inv.invoice_date_due),
                            'days_overdue': (fields.Date.today() - inv.invoice_date_due).days
                        }
                        for inv in overdue_invoices.sorted('invoice_date_due')[:5]
                    ]
                    
        except Exception as e:
            context_data['invoices'] = {'error': str(e)}
        
        # Add external comparison if requested
        if self.compare_external:
            context_data['external_benchmarks'] = self._search_external_data(
                f"business metrics {date_from.year}"
            )
        
        return context_data

    def _call_groq_api(self, question, context_data):
        """Call Groq API with enhanced context"""
        api_key = self._get_groq_api_key()
        
        if not api_key:
            return "Error: Please configure Groq API key in Settings > Technical > System Parameters (key: ai_query.groq_api_key) or enter it in the query form."
        
        url = "https://api.groq.com/openai/v1/chat/completions"
        
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        
        analysis_instructions = {
            'basic': 'Focus on numerical data and key metrics only.',
            'standard': 'Provide balanced analysis with numbers and key text insights.',
            'deep': 'Provide comprehensive analysis including trends, patterns, text insights, and external comparisons.'
        }
        
        system_prompt = f"""You are an expert AI business analyst with access to comprehensive Odoo ERP data.

ANALYSIS DEPTH: {analysis_instructions.get(self.analysis_depth, 'Standard')}

AVAILABLE DATA:
{json.dumps(context_data, indent=2)}

INSTRUCTIONS:
1. Analyze both numerical AND text data provided
2. Identify trends, patterns, and anomalies
3. Compare different metrics (e.g., sales vs invoices, tasks vs completion rates)
4. Highlight top performers and areas needing attention
5. Provide actionable recommendations
6. If external benchmarks are available, compare internal performance with industry standards
7. Reference specific names, descriptions, and details from the text data
8. Structure your response with clear sections and bullet points
9. Be specific with numbers, percentages, and examples

Provide clear, actionable, data-driven insights."""

        payload = {
            "model": "llama-3.3-70b-versatile",  # More powerful model for text analysis
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": question}
            ],
            "temperature": 0.7,
            "max_tokens": 2048
        }
        
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=45)
            response.raise_for_status()
            result = response.json()
            return result['choices'][0]['message']['content']
        except requests.exceptions.RequestException as e:
            return f"API Error: {str(e)}"
        except Exception as e:
            return f"Error: {str(e)}"

    def _call_huggingface_api(self, question, context_data):
        """Call HuggingFace Inference API with enhanced context"""
        api_key = self.api_key
        
        if not api_key:
            return "Error: Please enter your HuggingFace API key in the form."
        
        url = "https://api-inference.huggingface.co/models/mistralai/Mistral-7B-Instruct-v0.2"
        
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        
        prompt = f"""[INST] You are an expert business analyst. Analyze this comprehensive Odoo ERP data including both numerical and text information:

{json.dumps(context_data, indent=2)}

Question: {question}

Provide detailed analysis covering:
- Key metrics and trends
- Text insights from descriptions and notes
- Comparisons between different areas
- Top performers and areas needing attention
- Actionable recommendations

Use specific examples and data points in your analysis. [/INST]"""
        
        payload = {
            "inputs": prompt,
            "parameters": {
                "max_new_tokens": 1024,
                "temperature": 0.7
            }
        }
        
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=60)
            response.raise_for_status()
            result = response.json()
            return result[0]['generated_text'].split('[/INST]')[-1].strip()
        except Exception as e:
            return f"Error: {str(e)}"

    def action_process_query(self):
        """Process the AI query with enhanced analysis"""
        self.ensure_one()
        
        self.write({
            'state': 'processing', 
            'error_message': False,
            'answer': 'Processing your query... This may take 10-30 seconds for deep analysis.'
        })
        self.env.cr.commit()  # Commit to show processing message
        
        try:
            # Gather context data
            context_data = self._get_data_context()
            
            # Call appropriate AI provider
            if self.ai_provider == 'groq':
                answer = self._call_groq_api(self.question, context_data)
            elif self.ai_provider == 'huggingface':
                answer = self._call_huggingface_api(self.question, context_data)
            else:
                answer = "Error: Unknown AI provider"
            
            if answer.startswith("Error:"):
                self.write({
                    'state': 'error',
                    'error_message': answer,
                    'answer': answer
                })
            else:
                # Add metadata to answer
                enhanced_answer = f"""ANALYSIS RESULTS
==================

Period: {self.date_from or 'Last 30 days'} to {self.date_to or 'Today'}
Analysis Depth: {dict(self._fields['analysis_depth'].selection)[self.analysis_depth]}
Text Data Included: {'Yes' if self.include_text_data else 'No'}
External Comparison: {'Yes' if self.compare_external else 'No'}

{answer}

---
Generated at: {fields.Datetime.now()}
"""
                self.write({
                    'state': 'done',
                    'answer': enhanced_answer
                })
                
        except Exception as e:
            self.write({
                'state': 'error',
                'error_message': str(e),
                'answer': f"Processing Error: {str(e)}"
            })
        
        return True

    @api.model
    def create(self, vals):
        if 'name' not in vals or not vals['name']:
            vals['name'] = vals.get('question', 'Query')[:50]
        return super(AIQuery, self).create(vals)