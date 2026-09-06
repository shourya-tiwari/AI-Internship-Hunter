# AI Internship Hunter

> **An AI-powered autonomous internship discovery and outreach system that continuously discovers AI companies, researches them, identifies decision-makers, generates personalized outreach, automates applications, and manages the complete internship pipeline.**

---

# Vision

Finding internships should not involve manually searching hundreds of websites, researching every company, finding the right people, writing personalized emails, tracking applications in spreadsheets, and remembering follow-ups.

The goal of this project is to automate **everything except the human interaction**.

The system should continuously search for opportunities, research companies, identify the best contacts, generate personalized outreach, send emails, track conversations, and keep the entire pipeline organized.

Instead of spending hours every week looking for internships, the user simply reviews opportunities and focuses on interviews.

---

# Objectives

- Discover new AI companies automatically.
- Find relevant engineering decision-makers.
- Research companies using AI.
- Generate highly personalized outreach.
- Automate email sending.
- Track the complete application lifecycle.
- Never lose track of follow-ups.
- Continuously discover new opportunities.

---

# Core Workflow

```text
Daily Scheduler
        │
        ▼
Discover Companies
        │
        ▼
Filter & Score Companies
        │
        ▼
Find Decision Makers
        │
        ▼
Find Public Contact Information
        │
        ▼
Research Company
        │
        ▼
Generate "Why This Company"
        │
        ▼
Choose Best Resume
        │
        ▼
Generate Outreach
        │
        ▼
Email Queue
        │
        ├──────────────┐
        ▼              ▼
Manual Mode      Bulk Automation
        │              │
        ▼              ▼
Send Emails
        │
        ▼
Track Replies
        │
        ▼
Follow-up Automation
        │
        ▼
Dashboard & Analytics
```

---

# Feature 1 — Automated Company Discovery

## Purpose

Continuously discover companies hiring in AI/ML without manually browsing job portals.

---

## Sources

- Wellfound
- LinkedIn Jobs
- YC Companies
- Peak XV Portfolio
- Accel Portfolio
- Lightspeed Portfolio
- Nexus Venture Partners
- Blume Ventures
- Company Career Pages
- Greenhouse
- Lever
- Ashby

---

## Schedule

Runs every day.

Example:

```
09:00 AM

↓

Discover new companies

↓

Remove duplicates

↓

Update database
```

---

## Data Stored

- Company Name
- Website
- Careers Page
- LinkedIn
- Location
- Company Size
- Funding Stage
- AI Domain
- Hiring Status
- Internship Availability
- Date Added

---

# Feature 2 — Automated Contact Discovery

## Purpose

Find the right engineering decision-makers automatically.

Instead of contacting HR, prioritize technical leadership.

---

## Roles

- Founder
- Co-Founder
- CTO
- VP Engineering
- Head of Engineering
- Engineering Manager
- AI Lead
- ML Lead
- Hiring Manager

---

## Data Stored

- Name
- Role
- LinkedIn
- GitHub (if applicable)
- Public work email (if available)
- Company contact email
- Confidence Score

---

# Feature 3 — Automated Company Research

## Purpose

Automatically research every company before outreach.

---

## AI Generates

### Company Overview

- What they build
- Industry
- Main products

### Technical Overview

- AI focus
- Technologies
- Products
- Stack (when inferable)

### Hiring Intelligence

- Internship openings
- Recent hiring
- Growth

### Business Intelligence

- Funding
- Investors
- Recent News
- Company Growth

### Candidate Fit

Why your profile matches.

### Store the details in the database of every company that we see, and avoid duplicates.

---

# Feature 4 — Automated Outreach Generation

## Purpose

Generate personalized outreach automatically.

---

## Inputs

- Company Research
- Contact Role
- Resume
- Projects
- Portfolio
- GitHub

---

## Outputs

### Cold Email

Personalized.

---

### LinkedIn Connection Request

Short version.

---

### Follow-up #1

If no reply.

---

### Follow-up #2

Final follow-up.

---

## Resume Matching

Automatically attach the best resume.

Example

```
Company → LLM

↓

LLM Resume
```

```
Company → Robotics

↓

Robotics Resume
```

---

# Feature 5 — Automated Email Sending

## Purpose

Automate the complete email pipeline.

---

# Mode 1 — Manual Approval

```
Generate

↓

Queue

↓

Review

↓

Approve

↓

Send
```

Recommended for:

- Dream companies
- High priority startups

---

# Mode 2 — Bulk Automation

```
Generate

↓

Queue

↓

Auto Send

↓

Random Delay

↓

Track
```

Recommended for:

- Startup outreach
- Large outreach campaigns

---

## Smart Scheduling

Instead of

```
9:00
9:01
9:02
9:03
```

Randomize

```
9:14

10:02

11:27

1:18

3:41
```

---

## Safety Limits

- Maximum emails per day
- Maximum emails per company
- Cooldown support
- Pause all emails
- Manual override

---

# Feature 6 — Reply & Follow-up Automation

## Purpose

Never lose track of conversations.

---

Automatically

- Detect replies
- Update status
- Schedule follow-up
- Generate follow-up
- Stop after reply
- Stop after maximum follow-ups

---

## Statuses

- Drafted
- Waiting for Approval
- Waiting for Cooldown
- Scheduled
- Sending
- Sent
- Replied
- Follow-up Due
- Closed

---

# Feature 7 — Daily Intelligence Report

Generated every morning.

Example

```
Today's Report

8 new AI companies

15 engineering contacts

5 internships discovered

7 public work emails found

3 follow-ups due

2 interview invitations
```

---

# Feature 8 — Internship Dashboard

## Companies

- Total Companies
- High Priority
- Applied
- Pending

---

## Contacts

- Found
- Contacted
- Waiting

---

## Emails

- Drafted
- Scheduled
- Sent
- Replies

---

## Interviews

- Screening
- Technical
- HR
- Offer
- Rejected

---

## Analytics

- Reply Rate
- Interview Rate
- Offer Rate

---

# Feature 9 — Smart Notifications

Notify when

- New internship
- New company
- New engineering contact
- Public work email found
- Follow-up due
- Interview scheduled
- Positive reply

Supports

- Telegram
- Discord
- Email

---

# Stretch Feature — Duplicate Detection

Prevent

- Duplicate companies
- Duplicate contacts
- Duplicate jobs
- Duplicate emails

---

# Stretch Feature — Company Cooldown

## Goal

Avoid emailing multiple employees from the same company too quickly.

**Important:** Emails are **never discarded** because of cooldown. They are only **delayed and queued**.

---

## Example

Contacts discovered:

- CTO
- Engineering Manager
- AI Lead
- Senior ML Engineer

Cooldown = 7 days

```
Day 1

↓

Email CTO

↓

Day 8

↓

Email Engineering Manager

↓

Day 15

↓

Email AI Lead

↓

Day 22

↓

Email Senior ML Engineer
```

Every contact remains in the pipeline.

---

## Queue States

- Drafted
- Waiting for Cooldown
- Waiting for Approval
- Scheduled
- Sending
- Sent
- Replied
- Follow-up Due
- Closed

---

## Smart Cooldown

If someone from the company replies:

```
Pause remaining queued emails

↓

Notify user

↓

User decides

Resume Queue

or

Cancel Queue
```

---

## Manual Controls

User can

- Skip cooldown
- Send immediately
- Remove from queue
- Change cooldown
- Reorder queue

---

# Stretch Feature — Personalization Score

Every generated email receives an AI score.

Example

```
Personalization Score

94/100

✓ Mentioned company product

✓ Mentioned AI domain

✓ Mentioned recipient role

✓ Referenced latest company news

✗ Could be more specific
```

Low scoring emails can be regenerated.

---

# Stretch Feature — Resume Matching

Automatically choose

- LLM Resume
- Robotics Resume
- Computer Vision Resume
- Backend Resume

based on company profile.

---

# Stretch Feature — Conversation Memory

When a reply arrives

Load

- Previous Emails
- Company Research
- Contact History

Generate a contextual draft reply for review.

---

# Stretch Feature — Weekly Analytics

Every Sunday

Generate

```
Companies Contacted

Emails Sent

Reply Rate

Interview Rate

Offer Rate

Best Email Template

Best Subject Line

Highest Converting Company Category

Companies to Follow Up

Companies to Prioritize
```

---

# Why This Company Generator

Before every outreach

Generate

```
Why This Company

• Recently launched an enterprise AI platform

• Strong LLM engineering team

• Small team where interns can contribute directly
```

Uses

- Company website
- News
- Products
- Hiring
- AI domain

Purpose

- Better personalization
- Better interview preparation
- Better motivation statements

---

# Tech Stack

## Backend

- FastAPI

---

## Workflow Automation

- n8n

---

## Database

- Supabase (PostgreSQL)

---

## Frontend

- Next.js
- Tailwind CSS

---

## AI

- OpenAI
- OpenRouter

---

## Email

- Gmail API

---

## Notifications

- Telegram Bot
- Discord Bot

---

## Deployment

- Docker
- Railway / VPS

---

# Future Enhancements

- Chrome Extension for one-click company capture
- Calendar integration for interview scheduling
- Resume version management UI
- Multi-language outreach
- Referral discovery through alumni networks
- ATS resume optimization suggestions
- Interview preparation based on company and role
- Voice assistant for daily internship briefings

---

# Guiding Principles

- Automate repetitive work.
- Keep the user in control.
- Personalize every interaction.
- Never spam companies.
- Maintain a professional outreach cadence.
- Build long-term relationships, not just applications.
- Design every feature to save time while improving outreach quality.