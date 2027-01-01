from memeboard import app, installer

if installer.needed():
    installer.main()
else:
    app.main()
