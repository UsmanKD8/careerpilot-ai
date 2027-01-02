"""Write the tuning and test CVs for the ranking study (data/samples/eval/ranking_sets.json).

All CVs are fictional. Relevance: 2 = target category, 1 = related category. The related categories
come from one fixed table, written before any score was computed and used for every CV.
"""
import json
from pathlib import Path

RELATED = {
    "Data Analyst": ["Business Analyst", "Data Scientist", "Data Engineer"], "Business Analyst": ["Data Analyst", "Product Manager", "Project Manager"],
    "Data Scientist": ["Machine Learning Engineer", "Data Analyst", "AI Engineer"], "Data Engineer": ["Database Administrator", "Cloud Engineer", "Backend Developer"],
    "Machine Learning Engineer": ["AI Engineer", "Data Scientist", "NLP Engineer", "Computer Vision Engineer"],
    "AI Engineer": ["Machine Learning Engineer", "Data Scientist", "NLP Engineer", "Computer Vision Engineer"],
    "Backend Developer": ["Software Engineer", "Full Stack Developer", "Python Developer"], "Frontend Developer": ["Full Stack Developer", "UI/UX Designer", "Software Engineer"],
    "Full Stack Developer": ["Frontend Developer", "Backend Developer", "Software Engineer"], "Software Engineer": ["Backend Developer", "Full Stack Developer", "Python Developer"],
    "Mobile Developer": ["Software Engineer", "Frontend Developer"], "QA Engineer": ["Software Engineer"],
    "DevOps Engineer": ["Cloud Engineer", "Software Engineer"], "Cloud Engineer": ["DevOps Engineer", "IT Support"],
    "Cybersecurity Analyst": ["IT Support", "Cloud Engineer"], "IT Support": ["Cybersecurity Analyst", "Database Administrator"],
    "Database Administrator": ["Data Engineer", "IT Support"], "UI/UX Designer": ["Frontend Developer", "Product Manager"],
    "Product Manager": ["Project Manager", "Business Analyst"], "Project Manager": ["Product Manager", "Business Analyst"],
    "Marketing": ["Sales"], "Sales": ["Marketing"], "Finance & Accounting": ["Business Analyst"]}
TUNING = {
    "Data Analyst": "Statistics graduate. Cleaned survey data in Excel and SQL and built Power BI dashboards for weekly sales. Used Python and pandas for reports and presented trends to managers.",
    "Data Engineer": "Built ETL pipelines with Apache Spark, Airflow and Python. Loaded data into Snowflake and a PostgreSQL data warehouse and monitored data quality checks.",
    "Machine Learning Engineer": "Trained and deployed machine learning models with TensorFlow and Scikit-learn. Built feature pipelines, tracked experiments and served models with Docker and Kubernetes.",
    "Frontend Developer": "Developed responsive pages with HTML, CSS, JavaScript and React. Converted Figma designs into reusable components and improved page speed and accessibility.",
    "Backend Developer": "Wrote REST APIs in Java with Spring Boot and MySQL. Designed database schemas, added caching with Redis and wrote unit tests for microservices.",
    "Mobile Developer": "Created Android apps in Kotlin and iOS screens in Swift. Published two apps, connected REST APIs and fixed crashes reported by users.",
    "DevOps Engineer": "Automated builds with Jenkins and GitHub Actions. Managed Kubernetes clusters, Terraform scripts and monitoring with Prometheus and Grafana on Linux servers.",
    "Cybersecurity Analyst": "Monitored SIEM alerts, investigated incidents and ran vulnerability scans. Familiar with firewalls, network security, risk assessment and the NIST framework.",
    "QA Engineer": "Wrote test cases and automated regression tests with Selenium and Java. Logged defects in Jira and worked with developers in Agile sprints.",
    "UI/UX Designer": "Designed wireframes and interactive prototypes in Figma and Adobe XD. Ran user research sessions and usability tests and kept a design system.",
    "Product Manager": "Owned the product roadmap for a payments app. Interviewed customers, wrote user stories, prioritised the backlog and measured adoption with the engineering team.",
    "Project Manager": "Planned project schedules, budgets and risks for construction and IT projects. Led meetings with stakeholders and tracked progress in Microsoft Project.",
    "Marketing": "Ran social media campaigns and email marketing. Wrote content, improved SEO and reported campaign results with Google Analytics.",
    "Sales": "Managed a territory of business customers, made cold calls, presented products and negotiated contracts. Used Salesforce CRM and exceeded the sales quota.",
    "Finance & Accounting": "Prepared monthly financial statements, bank reconciliations and tax files. Handled accounts payable and receivable in QuickBooks and supported the audit.",
    "IT Support": "Solved hardware, printer and network problems for office users. Installed Windows, managed Active Directory accounts and answered help desk tickets."}
TEST = {
    "Data Analyst": "Economics student who likes numbers. Analysed hospital waiting times with SQL queries, made Tableau charts and explained the findings in a short presentation. Good with Excel pivot tables.",
    "Data Scientist": "Used regression, clustering and hypothesis testing in Python to predict customer churn. Comfortable with statistics, R, experiments and explaining models to business teams.",
    "Data Engineer": "Moved nightly batch jobs to Azure Data Factory and Databricks. Modelled tables for analytics, wrote SQL and Python transformations and documented data lineage.",
    "AI Engineer": "Built a question answering assistant with large language models, LangChain and vector search. Evaluated prompts, fine-tuned transformers in PyTorch and exposed the model through FastAPI.",
    "Full Stack Developer": "Made a booking website with React, Node.js, Express and MongoDB. Wrote both the user interface and the APIs, added login and deployed it on AWS.",
    "Backend Developer": "Three years of server side work with C#, .NET Core and SQL Server. Built web APIs, message queues and background services and reviewed code.",
    "Mobile Developer": "Flutter and Dart developer. Released a delivery app for Android and iPhone with maps, push notifications and offline storage.",
    "Cloud Engineer": "Migrated company servers to AWS. Configured EC2, S3, VPC networks and IAM roles, wrote Terraform templates and reduced the monthly cloud bill.",
    "Cybersecurity Analyst": "Tested web applications for weaknesses, wrote penetration testing reports and helped teams to patch systems. Studied encryption, access control and incident response.",
    "Database Administrator": "Looked after Oracle and SQL Server databases. Planned backups and recovery, tuned slow queries, managed user permissions and upgraded versions.",
    "QA Engineer": "Manual and API tester. Used Postman and Cypress, prepared test plans, checked releases and reported bugs with clear steps.",
    "UI/UX Designer": "Graphic design graduate who moved to digital products. Drew user flows, personas and high fidelity mockups in Sketch and Figma and tested them with real users.",
    "Business Analyst": "Collected requirements from departments, drew process maps and wrote functional specifications. Organised user acceptance testing and prepared reports for management.",
    "Marketing": "Planned a brand launch, worked with designers and influencers, bought Google Ads and Facebook ads and followed the budget and the leads.",
    "Sales": "Retail and B2B account executive. Found new clients, prepared proposals, closed deals and kept long term customer relationships.",
    "Finance & Accounting": "Assistant accountant with experience in general ledger, payroll, budgeting and variance analysis. Prepared invoices and month end closing in SAP."}


def rows(split, cvs):
    return [{"id": f"{split}_{i}", "label": c, "resume": t, "category_relevance": {c: 2, **{r: 1 for r in RELATED[c]}}}
            for i, (c, t) in enumerate(cvs.items(), 1)]


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "data" / "samples" / "eval" / "ranking_sets.json"
    about = "Fictional CVs. Written with an AI assistant before any score was computed; not checked by recruiters."
    out.write_text(json.dumps({"_about": about, "tuning": rows("tune", TUNING), "test": rows("test", TEST)}, indent=1), encoding="utf-8")
