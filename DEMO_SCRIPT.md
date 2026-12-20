# Demo video script (target: 2:30, hard limit 3:00)

Record your screen (OBS, or Win+G on Windows) with the live Amplify URL open, and read this aloud.

**0:00–0:20 · Hook (home page)**
"Every December someone runs the Secret Santa on WhatsApp. Couples draw each other, the organiser knows every pair, and when one person drops out two days before, the whole thing falls apart. This is Secret Santa, Sorted. It runs on AWS Amplify, Lambda and DynamoDB."

**0:20–0:50 · Create and join**
Create "College gang 2026", ₹500, 25 December. Show the join link. In a second browser window, join as Simran (Patna, wishlist), then Aman, Riya and Kabir.
"Friends join from one link with their city and a wishlist. No sign-up."

**0:50–1:15 · Rules and the draw**
Add the rule Aman ✕ Riya. Click Draw.
"Aman and Riya are a couple, so they can't draw each other. The draw is a perfect bipartite matching, not shuffle-and-hope. If the rules make a draw impossible, it says exactly who's blocking it." (Optional: show the error by adding impossible rules in a 3-person group.)
"Notice the organiser can't see the pairs."

**1:15–1:45 · A private page**
Open "See who I got".
"Each person sees only their own match. Different city, so it tells me to post by 20 December. I can ask my person a question anonymously." Ask "Tea or coffee?" Switch to that person's link and show the question with no name, then answer it.

**1:45–2:15 · The dropout**
In the organiser view, mark Kabir as dropped out.
"Kabir can't make it. Instead of redrawing, we hand his giftee to his Santa. Usually one match changes, at most two, and only those people get a notice. Everyone else's surprise stays intact."
Show the activity log line, then the notice on the affected person's page.

**2:15–2:45 · Where AWS fits**
Show the AWS console: Amplify app (live URL), the Lambda function (code, Function URL), the DynamoDB table (Explore items → one item per group). Optionally show `deploy.sh` running in CloudShell.
"The frontend is on Amplify Hosting. The whole API is one Python Lambda behind a Function URL. Each group is one DynamoDB item, written with a version check so two people joining at once can't clash. One script deploys it all from CloudShell, on the free tier."

**2:45–2:55 · Close**
"Secret Santa, Sorted. Team Kaleshi_Coderz. Thanks!"
