-- Personal Agent OS - MVP Task & Skills Database
-- 几天可完成版本,只保留核心功能

-- 1. 任务表(替代Vikunja)
CREATE TABLE tasks (
    id TEXT PRIMARY KEY,  -- TASK-20261101-001
    title TEXT NOT NULL,
    description TEXT,
    category TEXT NOT NULL,  -- learning/career/project/research
    status TEXT NOT NULL DEFAULT 'inbox',  -- inbox/todo/doing/done/blocked
    priority INTEGER DEFAULT 2,  -- 1=高 2=中 3=低

    -- 职业相关
    job_target TEXT,  -- 目标岗位(供应链分析师/数据分析师)
    skills_required TEXT,  -- JSON: ["Excel", "SQL", "Python"]

    -- 时间
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    due_date DATE,
    completed_at DATETIME,

    -- 证据链接
    deliverable_path TEXT,  -- 交付物路径
    knowledge_refs TEXT  -- JSON: [doc_ids]
);

-- 2. 工作技能量化表(核心创新)
CREATE TABLE work_skills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    skill_name TEXT NOT NULL UNIQUE,  -- Excel, SQL, Python, 供应链分析
    category TEXT NOT NULL,  -- technical/domain/soft

    -- 量化指标
    proficiency_level INTEGER DEFAULT 0,  -- 0-5级
    evidence_count INTEGER DEFAULT 0,  -- 证明材料数量
    last_used DATE,

    -- 职业相关
    market_demand INTEGER DEFAULT 0,  -- 市场需求度(0-100)
    target_jobs TEXT,  -- JSON: ["供应链分析师", "数据分析师"]

    -- 学习追踪
    learning_hours REAL DEFAULT 0,
    practice_projects INTEGER DEFAULT 0,

    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 3. 技能证据表(关键创新)
CREATE TABLE skill_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    skill_id INTEGER NOT NULL,
    evidence_type TEXT NOT NULL,  -- project/course/certification/work_sample

    title TEXT NOT NULL,
    description TEXT,
    file_path TEXT,  -- Excel文件/SQL脚本/Python代码
    external_url TEXT,  -- GitHub/项目链接

    -- 量化数据
    complexity_score INTEGER DEFAULT 1,  -- 1-10复杂度
    quality_score INTEGER DEFAULT 3,  -- 1-5质量评分

    date_created DATE NOT NULL,
    verified BOOLEAN DEFAULT 0,  -- 是否经过验证

    FOREIGN KEY (skill_id) REFERENCES work_skills(id)
);

-- 4. 职业目标表
CREATE TABLE career_goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_title TEXT NOT NULL,  -- 供应链数据分析师
    company_type TEXT,  -- 制造业/电商/物流
    target_salary_min INTEGER,
    target_deadline DATE,

    -- 需求分析
    required_skills TEXT,  -- JSON: 从招聘信息提取
    gap_analysis TEXT,  -- 差距分析

    status TEXT DEFAULT 'active',  -- active/paused/achieved
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 5. 知识库索引(轻量)
CREATE TABLE knowledge_docs (
    id TEXT PRIMARY KEY,  -- DOC-xxx
    title TEXT NOT NULL,
    file_path TEXT NOT NULL,  -- Markdown路径
    category TEXT,  -- learning/career/tech/project
    tags TEXT,  -- JSON: ["SQL", "教程"]

    -- 来源
    source_url TEXT,
    source_type TEXT,  -- web/pdf/course/self_written

    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    last_accessed DATETIME
);

-- 6. 学习记录表
CREATE TABLE learning_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    skill_id INTEGER,
    duration_minutes INTEGER NOT NULL,
    activity_type TEXT NOT NULL,  -- study/practice/project
    notes TEXT,
    progress_rating INTEGER,  -- 1-5 自评

    session_date DATE NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (skill_id) REFERENCES work_skills(id)
);

-- 7. DSH定时任务日志
CREATE TABLE automation_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_name TEXT NOT NULL,  -- 爬虫名称
    status TEXT NOT NULL,  -- success/partial/failed
    items_processed INTEGER DEFAULT 0,
    error_message TEXT,
    execution_time REAL,  -- 秒

    ran_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 索引
CREATE INDEX idx_tasks_status ON tasks(status, priority);
CREATE INDEX idx_tasks_category ON tasks(category);
CREATE INDEX idx_skills_category ON work_skills(category, proficiency_level);
CREATE INDEX idx_evidence_skill ON skill_evidence(skill_id);
CREATE INDEX idx_knowledge_category ON knowledge_docs(category);

-- 视图: 技能掌握度总览
CREATE VIEW skills_mastery_report AS
SELECT
    ws.skill_name,
    ws.category,
    ws.proficiency_level,
    ws.evidence_count,
    COUNT(se.id) as verified_evidence_count,
    SUM(ls.duration_minutes) as total_learning_minutes,
    ws.market_demand,
    ws.last_used
FROM work_skills ws
LEFT JOIN skill_evidence se ON ws.id = se.skill_id AND se.verified = 1
LEFT JOIN learning_sessions ls ON ws.id = ls.skill_id
GROUP BY ws.id
ORDER BY ws.proficiency_level DESC, ws.evidence_count DESC;

-- 视图: 职业准备度
CREATE VIEW career_readiness AS
SELECT
    cg.job_title,
    cg.target_deadline,
    json_extract(cg.required_skills, '$') as required_skills,
    GROUP_CONCAT(ws.skill_name) as owned_skills,
    COUNT(DISTINCT ws.id) as owned_skill_count,
    json_array_length(cg.required_skills) as required_skill_count,
    CAST(COUNT(DISTINCT ws.id) * 100.0 / json_array_length(cg.required_skills) AS INTEGER) as readiness_percentage
FROM career_goals cg
LEFT JOIN work_skills ws ON json_type(cg.required_skills, '$[' || ws.skill_name || ']') IS NOT NULL
WHERE cg.status = 'active'
GROUP BY cg.id;
