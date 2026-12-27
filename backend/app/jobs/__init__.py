"""Background work: a queue in the database, and threads in the application.

A request saves a job together with the record it is about, and answers at once. A worker
thread then does the work. If the server stops meanwhile, the job is started again.
"""
