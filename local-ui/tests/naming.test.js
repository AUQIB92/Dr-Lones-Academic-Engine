import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  courseMaterialFilename, downloadNameForPath, padLectureNo, syllabusFilename,
} from '../server/naming.js';

test('canonical download filename: <COURSE>_<LecNo>_<MaterialType>.<ext>', () => {
  assert.equal(padLectureNo('1'), '01');
  assert.equal(padLectureNo('01'), '01');
  assert.equal(padLectureNo('12'), '12');
  assert.equal(padLectureNo('1a'), '01a');
  assert.equal(padLectureNo(''), '');
  assert.equal(courseMaterialFilename({ courseCode: 'dbms', lectureNumber: '1', materialType: 'Slides', ext: '.pdf' }), 'DBMS_01_Slides.pdf');
  assert.equal(courseMaterialFilename({ courseCode: 'DBMS', lectureNumber: '01', materialType: 'Notes', ext: 'PDF' }), 'DBMS_01_Notes.pdf');
  assert.equal(courseMaterialFilename({ courseCode: 'DBMS', lectureNumber: '2', materialType: 'Assignment', ext: '.pdf' }), 'DBMS_02_Assignment.pdf');
  assert.equal(courseMaterialFilename({ courseCode: 'DBMS', lectureNumber: '1', materialType: 'Slides', ext: '.html' }), 'DBMS_01_Slides.html');
  assert.equal(syllabusFilename('DBMS'), 'DBMS_Syllabus.md');
});

test('downloadNameForPath maps every workspace material type', () => {
  assert.equal(downloadNameForPath('Slides/DBMS/01-course-orientation-dbms-landscape.pdf'), 'DBMS_01_Slides.pdf');
  assert.equal(downloadNameForPath('Notes/DBMS/02-file-systems-vs-dbms-architectures-notes.pdf'), 'DBMS_02_Notes.pdf');
  assert.equal(downloadNameForPath('Assignments/DBMS/02-file-systems-vs-dbms-architectures-assignment.pdf'), 'DBMS_02_Assignment.pdf');
  assert.equal(downloadNameForPath('Assignments/DBMS/01-course-orientation-dbms-landscape-solutions.pdf'), 'DBMS_01_Assignment_Key.pdf');
  assert.equal(downloadNameForPath('Labs/DBMS/01-lab.pdf'), 'DBMS_01_Lab.pdf');
  assert.equal(downloadNameForPath('CompetitiveExam/DBMS/03-questions.pdf'), 'DBMS_03_Practice.pdf');
  assert.equal(downloadNameForPath('CompetitiveExam/DBMS/03-answers.pdf'), 'DBMS_03_Practice_Answers.pdf');
  assert.equal(downloadNameForPath('Videos/DBMS/01-explainer.mp4'), 'DBMS_01_Video.mp4');
  assert.equal(downloadNameForPath('Videos/DBMS/01-storyboard.md'), 'DBMS_01_Video_Storyboard.md');
  assert.equal(downloadNameForPath('InstructorHandouts/DBMS/01-handout.pdf'), 'DBMS_01_Handout.pdf');
  assert.equal(downloadNameForPath('syllabi/DBMS.md'), 'DBMS_Syllabus.md');
  assert.equal(downloadNameForPath('syllabi/DBMS-lecture-schedule.md'), 'DBMS_Lecture_Schedule.md');
  assert.equal(downloadNameForPath('syllabi/DBMS-plans/01-intro.md'), 'DBMS_01_Lecture_Plan.md');
  assert.equal(downloadNameForPath('docs/slides/DBMS/01-intro.pdf'), 'DBMS_01_Slides.pdf');
  // unknown paths keep their original basename
  assert.equal(downloadNameForPath('master_supporting_docs/DBMS/books/CLRS.pdf'), 'CLRS.pdf');
});
