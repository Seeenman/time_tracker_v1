# time_tracker_v1

## Abstract
Time Tracker V1 is a command line app written in Python that helps you track what you do with your time.
Time Tracker is intended to motivate you to spend your time wisely and give you insights into how you are spending your time so that you can make better decisions in the future. 
It can be used for work, studying, chores, fitness, reading, etc. 
Whatever the use case may be, Time Tracker helps you track how you are spending your time. 

## Features

### Time tracking

#### Timer mode
Timer mode allows you to specify what you are working on and then start a timer that tracks how long you have worked on that task. 
Stop the timer when you are done working on that task. 
Time Tracker keeps track of previous task names, so you can quickly restart a timer for a task you have worked on in the past.

#### Entry mode
Enter in a task and the amount of time worked on that task after the task was completed. 

### Organization

#### Tags
Add as many tags as you want to a task to help organize and track different types of tasks. 
For example, after working on a coding project for work you could add the tags #work and #coding

#### Projects
Add up to one project to a task to keep track of tasks that are part of a larger project. 
For example, if you are reading a section of a textbook for your real analysis class, you could add it to the project `real_analysis`.

#### Views
You can filter previous tasks by the following criteria 
- A time period 
  - This week, last week, two weeks ago, etc. 
  - This month, last month, two months ago, etc. 
  - This year, last year, two years ago, etc. 
  - A custom time period
- Tags 
  - Filter based on any number of tags
- project
  - filter based on a specified project