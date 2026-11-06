"""Fictional resumes and job descriptions used to generate the sample data set."""

RESUMES: dict[str, str] = {
    "resume_data_scientist": """\
Aarav Mehta
Data Scientist | Bengaluru, India
aarav.mehta@example.com | +91 98765 43210 | linkedin.com/in/aarav-mehta | github.com/aaravm

SUMMARY
Data scientist with 4+ years of experience building machine learning and NLP solutions in
Python. Delivered models that reduced customer churn by 18% and automated document review.

SKILLS
Python, SQL, R, Pandas, NumPy, Scikit-learn, TensorFlow, PyTorch, NLP, spaCy, NLTK,
Hugging Face Transformers, Feature Engineering, A/B Testing, Tableau, Git, Docker, AWS, Agile

EXPERIENCE
Senior Data Scientist, FinNova Analytics | Jan 2023 - Present
- Built a churn-prediction model with XGBoost and Scikit-learn that reduced churn by 18%.
- Deployed NLP pipelines with spaCy and Hugging Face to classify 50,000 support tickets per day.
- Led a team of 3 analysts and mentored 2 interns on statistics and experimentation.
- Automated weekly reporting in Tableau, saving 12 hours of manual work per week.

Data Scientist, RetailMind | Jul 2021 - Dec 2022
- Designed A/B testing framework used by 6 product teams; improved conversion by 7%.
- Developed demand-forecasting models in Python and SQL with 92% accuracy.
- Containerised model APIs with Docker and deployed them on AWS EC2.

Data Analyst Intern, InsightWorks | Jan 2021 - Jun 2021
- Cleaned and analysed 2M rows of sales data with Pandas; built dashboards for leadership.

PROJECTS
Resume Screening with NLP - TF-IDF and BERT embeddings to rank 1,000 resumes; 0.87 F1 score.
Sentiment Analysis API - Flask REST API serving a PyTorch LSTM model.

EDUCATION
B.Tech in Computer Science, National Institute of Technology, 2017 - 2021, CGPA 8.6/10

CERTIFICATIONS
AWS Certified Cloud Practitioner
""",
    "resume_web_developer": """\
Priya Sharma
Full Stack Developer
priya.sharma@example.com | +1 415 555 0134 | github.com/priyasharma-dev

PROFESSIONAL SUMMARY
Full stack developer with 3 years of experience building responsive web applications with
React, Node.js and PostgreSQL.

TECHNICAL SKILLS
JavaScript, TypeScript, HTML, CSS, React, Redux, Next.js, Node.js, Express.js, REST APIs,
GraphQL, PostgreSQL, MongoDB, Git, GitHub, Jest, Tailwind CSS, Figma, Scrum

WORK EXPERIENCE
Software Engineer, CloudCart Inc. | March 2023 - Present
- Developed a React and Next.js storefront used by 120,000 monthly users.
- Built Node.js and Express.js REST APIs backed by PostgreSQL; cut p95 latency by 35%.
- Implemented unit tests with Jest, raising coverage from 40% to 85%.

Junior Web Developer, PixelCraft Studio | June 2021 - February 2023
- Created 15+ responsive client websites with HTML, CSS and JavaScript.
- Migrated a legacy jQuery dashboard to React, reducing bundle size by 50%.

PROJECTS
TaskFlow - Kanban productivity app built with React, GraphQL and MongoDB.
DevBlog - Markdown blogging platform with Next.js and Tailwind CSS.

EDUCATION
Bachelor of Science in Information Technology, State University, 2017 - 2021
""",
    "resume_ml_engineer": """\
Daniel Okafor
Machine Learning Engineer
daniel.okafor@example.com | +44 20 7946 0958 | linkedin.com/in/danielokafor | github.com/dokafor

SUMMARY
Machine learning engineer with 5 years of experience taking deep learning models from research
to production on cloud platforms.

SKILLS
Python, C++, PyTorch, TensorFlow, Deep Learning, Computer Vision, OpenCV, MLOps, MLflow,
Docker, Kubernetes, AWS, AWS SageMaker, GCP, Apache Airflow, Apache Spark, CI/CD,
GitHub Actions, Linux, FastAPI, Redis, PostgreSQL, System Design

EXPERIENCE
Senior Machine Learning Engineer, VisionAI Labs | Feb 2022 - Present
- Architected a Kubernetes-based model-serving platform handling 3M predictions per day.
- Reduced GPU inference cost by 42% by quantising PyTorch models and batching requests.
- Built CI/CD pipelines with GitHub Actions and MLflow for 20+ production models.

Machine Learning Engineer, DataForge | Aug 2019 - Jan 2022
- Trained computer-vision models with TensorFlow and OpenCV achieving 96% defect-detection accuracy.
- Orchestrated feature pipelines with Apache Airflow and Spark processing 2 TB per day.
- Deployed FastAPI microservices on AWS with Docker.

EDUCATION
Master of Science in Artificial Intelligence, University of Edinburgh, 2018 - 2019
Bachelor of Engineering in Electrical Engineering, University of Lagos, 2013 - 2017

PUBLICATIONS
Efficient Quantisation for Edge Vision Models, Workshop on Efficient ML, 2023
""",
    "resume_fresher": """\
Rohan Verma
rohan.verma@example.com

Objective
Recent graduate looking for an entry-level software role.

Education
Diploma in Computer Applications, City Polytechnic, 2022 - 2024

Skills
Python, HTML, CSS, Excel, Communication, Teamwork

Projects
Personal portfolio website using HTML and CSS.
Student attendance tracker in Python.
""",
}

JOBS: dict[str, str] = {
    "job_data_scientist": """\
Data Scientist - NLP (Hybrid, Bengaluru)

About the role
We are looking for a Data Scientist to build NLP and machine learning products that help
recruiters screen candidates fairly and efficiently.

Responsibilities
- Design, train and evaluate machine learning and NLP models in Python.
- Build data pipelines with SQL and Apache Spark.
- Deploy models as REST APIs using Docker and Kubernetes on AWS.
- Run A/B testing and communicate results to stakeholders.

Requirements
- Bachelor's or Master's degree in Computer Science, Statistics or a related field.
- 3+ years of experience in data science or machine learning.
- Strong Python, SQL, Pandas, Scikit-learn and Deep Learning (TensorFlow or PyTorch).
- Experience with NLP libraries such as spaCy, NLTK or Hugging Face.
- Solid knowledge of statistics and feature engineering.

Nice to have
- Experience with MLOps tools such as MLflow and Apache Airflow.
- Familiarity with GCP or Azure.
- Experience with Large Language Models.
""",
    "job_full_stack": """\
Full Stack Engineer

We are hiring a full stack engineer to build our next-generation SaaS platform.

What you'll do
- Build user interfaces in React and TypeScript.
- Develop REST APIs and GraphQL services with Node.js.
- Design PostgreSQL schemas and write performant SQL.
- Ship features through CI/CD pipelines on AWS using Docker.

Requirements:
- Bachelor's degree in Computer Science or equivalent field.
- 2-4 years of professional experience in web development.
- Strong JavaScript, TypeScript, React, HTML and CSS skills.
- Experience with unit testing (Jest) and Git.

Preferred:
- Next.js, Redis and Kubernetes experience.
- Agile/Scrum experience.
""",
    "job_ml_engineer": """\
Senior Machine Learning Engineer - Platform

Join our ML platform team to scale deep learning models serving millions of users.

Key responsibilities
- Productionise deep learning models built with PyTorch and TensorFlow.
- Own model deployment, monitoring and MLOps tooling (MLflow, Kubeflow).
- Build and maintain Kubernetes infrastructure with Terraform on GCP or AWS.
- Optimise inference performance with C++ and CUDA.

Minimum qualifications
- Master's degree in Computer Science, Artificial Intelligence or related technical field.
- 5+ years of experience in machine learning engineering.
- Expertise in Python, Docker, Kubernetes, CI/CD and Linux.
- Strong system design and distributed systems skills.

Preferred qualifications
- PhD in Machine Learning.
- Experience with Apache Spark, Apache Kafka and Apache Airflow.
- Publications at top ML venues.
""",
}
