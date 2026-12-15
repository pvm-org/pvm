# PVM — Project Version Management

## Clean-Room Exploration

Treat this as an independent, standalone exercise. Disregard any prior conversations, memories, user-specific preferences, previous work, or contextual information not explicitly provided in this prompt.

Use the contents of this prompt as the sole source of project-specific context, requirements, and constraints. Draw upon general knowledge, independent reasoning, and external research where appropriate.

Do not attempt to recover, infer, reproduce, or build upon any previous exploration of this concept. Arrive at your own conclusions independently, without anchoring on prior interpretations, proposals, or design decisions.

## Context

A common way to organize and manage a digital project is to create a folder on a computer, organize its contents into files and subfolders, and progressively develop that body of work over time. As the project evolves, previous versions may be preserved manually through duplicate files, backup folders, naming conventions, change logs, and other organizational practices.

Software engineers fundamentally do the same thing, with one important distinction: they often use Git to manage the evolution of their project folders.

From an everyday user's perspective, a Git repository is essentially an ordinary project folder with additional capabilities. It remains accessible through Finder or Windows Explorer, its contents can be organized however the user prefers, and its files can be worked on using existing applications.

The additional capabilities Git provides—including version history, checkpoints, comparison, recovery, experimentation, and merging changes—are not inherently specific to software development. They are broadly applicable to projects of many kinds.

A software engineer familiar with Git could readily use it to manage a book they are writing, a personal research project, or a collection of documents. They would naturally use whichever capabilities are relevant to the project, without necessarily adopting the same workflows, conventions, or practices they use for software development.

However, Git has predominantly been designed for software developers. Its terminology, conceptual models, interfaces, commands, and workflows largely reflect that context.

While anyone could learn to use Git as it exists today, there is an opportunity to make its capabilities more intuitive and accessible to a broader audience.

## Concept

Explore the design of a hypothetical tool called **PVM (Project Version Management)**, conceived as a general-purpose project version management system built as a wrapper or abstraction layer on top of Git.

Whereas Git is predominantly designed with software developers in mind, PVM would be designed for general-purpose use, without assuming that its users possess a software engineering background or are familiar with conventional version control systems.

The intention is not to reinvent version control, but to explore how its existing capabilities could be adapted, presented, and used more naturally by a broader audience.

## Objective

Examine Git's existing capabilities, commands, terminology, behaviors, and workflows, and explore what PVM should look like given its intended audience and purpose.

Consider:

- Core capabilities and the user intentions they address.
- Terminology, vocabulary, and conceptual models.
- Commands and everyday workflows.
- Default behaviors and configuration.
- Essential versus supplementary functionality.
- Opportunities to simplify, consolidate, or abstract underlying operations.
- Trade-offs between simplicity, intuitiveness, flexibility, and functionality.

Develop a comparative mapping of Git and the proposed PVM, organized around what users want to accomplish.

Evaluate existing terminology, concepts, and behaviors on their merits. Where changes are proposed, articulate what motivates them and why they would constitute an improvement for the intended audience.

## Relevant Precedent

Jujutsu (JJ) serves as a useful reference for this concept. It demonstrates how a version control system can offer its own terminology, commands, conceptual model, workflows, and default behaviors while using Git as an underlying storage backend and maintaining interoperability with it.

Although JJ is also predominantly oriented toward software development, it provides a relevant example of how the experience of using Git's underlying capabilities can be reconsidered without replacing the underlying infrastructure.

Consider JJ as an independent reference and source of inspiration, rather than a prescribed model for PVM or an additional system that must be comprehensively evaluated.

## Scope

For this initial exploration, focus exclusively on local projects managed on an individual's computer.

Exclude remote repositories, online hosting, synchronization, sharing, and collaboration.

The focus is on managing the evolution of a project's contents rather than conventional project management activities such as task tracking, scheduling, or resource planning.

## Guiding Principles

- Keep it simple (KISS).
- Start with what already exists and works.
- Retain existing terminology, concepts, and behaviors where appropriate.
- Change only what warrants changing.
- Do not assume that nontechnical users necessarily require fewer capabilities.
- Avoid unnecessarily prescribing a particular way of organizing or managing projects.
- Favor accessibility and intuitiveness without unnecessarily sacrificing power or flexibility.
- Allow more substantial departures from Git to emerge naturally from the exploration rather than treating them as objectives in themselves.

Apply first-principles reasoning, second-level thinking, and systems thinking throughout. Consider the rationale, implications, and relationships between proposed design decisions.

Treat this as an independent, exploratory design exercise. Begin with the fundamentals and progress incrementally, without prematurely expanding its scope or introducing unnecessary complexity.
