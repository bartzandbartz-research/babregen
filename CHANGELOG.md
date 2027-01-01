
## [4.2.0](https://github.com/bartzandbartz-research/babregen/compare/v4.1.1...v4.2.0) (2027-01-01)


### Bug Fixes

* **why:** mark a changed bundle as changed ([57e266e](https://github.com/bartzandbartz-research/babregen/commit/57e266edb6bb3fae3f65a666b9776accde3eeb74))


### Documentation

* **reference:** regenerate the pages of check_unit and add_intent ([487ee56](https://github.com/bartzandbartz-research/babregen/commit/487ee56f4b45d90f29d9ac60b7a63c23c604624f))


### Features

* **write:** let add intent name an evaluation that is still to be written ([ffb129a](https://github.com/bartzandbartz-research/babregen/commit/ffb129a5abacbbed6e68e494ad424ac151c35b1a))
* **checks:** warn when a list of the public names misses a new one (DELETE04) ([11e83e9](https://github.com/bartzandbartz-research/babregen/commit/11e83e9f194977da0d5eeef73e23d72c58f20f98))


## [4.1.1](https://github.com/bartzandbartz-research/babregen/compare/v4.1.0...v4.1.1) (2027-01-01)


### Bug Fixes

* **walk:** say that the counter of a judgement step counts answers ([91c97f9](https://github.com/bartzandbartz-research/babregen/commit/91c97f9136602f955baae23c5d15f9a1814ddc57))


### Features

* **ui:** drag the borders between the parts of the page ([6c6c1b6](https://github.com/bartzandbartz-research/babregen/commit/6c6c1b68406b1ae5bcbcabf221505aabfd612459))


## [4.1.0](https://github.com/bartzandbartz-research/babregen/compare/v4.0.0...v4.1.0) (2026-12-31)


### Bug Fixes

* **walk:** guide the judgement of a change in three steps ([994d9c3](https://github.com/bartzandbartz-research/babregen/commit/994d9c3020311fd2f2667fa9b79f6cae0e1bac3d))
* **walk:** show four lines around a change, not eight ([6a1d778](https://github.com/bartzandbartz-research/babregen/commit/6a1d778f9374cced7b3241dd6321ad6e30c03969))
* **walk:** name the part of the study and keep the question in view ([be8a75a](https://github.com/bartzandbartz-research/babregen/commit/be8a75a081fd4e2442b2c2718629f39c7b3cedcd))
* **suggest:** keep the error of a noticed change without a file and a line ([ef8edcd](https://github.com/bartzandbartz-research/babregen/commit/ef8edcd0ab8bcf91e43890e6cd548c1225f39f82))
* **walk:** say which accepted rebuild is scored again ([91f5af9](https://github.com/bartzandbartz-research/babregen/commit/91f5af9ea995aa718f6c278585011adbb961a855))


### Documentation

* **tutorials:** name the examples tag of release 4.0.0 ([e3ab8bf](https://github.com/bartzandbartz-research/babregen/commit/e3ab8bf17904164aad95d494e9a912ad6cc4d396))
* **api:** regenerate quartodoc reference stubs ([c82d1c0](https://github.com/bartzandbartz-research/babregen/commit/c82d1c0d68b309005038d74eb882553fe6271e88))
* **api:** regenerate quartodoc reference stubs ([66e719c](https://github.com/bartzandbartz-research/babregen/commit/66e719c9e348b1ebdd9d95fee3b1f4274b1c9fa1))
* **site:** publish the documentation on GitHub Pages ([1a31ca2](https://github.com/bartzandbartz-research/babregen/commit/1a31ca23b5a5ff9d4bd3fcd74527f62444001f3e))


### Features

* **walk:** leave every new sentence of the records to the model at once ([080316f](https://github.com/bartzandbartz-research/babregen/commit/080316fc6745da3a74b036f9690b8855c4d297bd))


## [4.0.0](https://github.com/bartzandbartz-research/babregen/compare/v3.1.0...v4.0.0) (2026-12-28)


### Bug Fixes

* **lms:** load the model under the key without the build ([8cb0ca0](https://github.com/bartzandbartz-research/babregen/commit/8cb0ca02ab5bc909cd4026e5b0350d14d792215a))
* **BREAKING:** **walk:** show what decides a question and the whole case on request - five helper functions for git, the state of a study and the protocol text are removed. ([b641180](https://github.com/bartzandbartz-research/babregen/commit/b6411803c48ac2600cda69499cabe979cc614c9f))
* **state:** show a change by its removed and added lines ([8c31c9b](https://github.com/bartzandbartz-research/babregen/commit/8c31c9b3a6cdfae795790e22029a917248c46edb))
* **walk:** ask no reason to split a place and write one of a thing in the singular ([55d09d4](https://github.com/bartzandbartz-research/babregen/commit/55d09d4e3248c009f861d2161538b6357bebd3e1))
* **lms:** keep the other models that fit and load the model again by itself ([a0a9262](https://github.com/bartzandbartz-research/babregen/commit/a0a926271dce403500561ad14d3d9dafe13504f8))
* **lms:** unload the model only where it is loaded ([6321a19](https://github.com/bartzandbartz-research/babregen/commit/6321a192a1f457a4d4dad6e1720fa381c53f5046))
* **decide:** show the lines that an advice names and read them forgivingly ([418907a](https://github.com/bartzandbartz-research/babregen/commit/418907aabc71824b5097b1e4494df8914f3e08df))
* **walk:** take the advice from the default model alone ([f0309d9](https://github.com/bartzandbartz-research/babregen/commit/f0309d9311bde4acb03c43bd3a2014ff78e693a3))
* **decide:** show an original only in the form of a coding reply ([cd14066](https://github.com/bartzandbartz-research/babregen/commit/cd14066cf6a1292bb11d64108d2c0a082908a02a))
* **decide:** show the original only beside the rebuild ([fb88624](https://github.com/bartzandbartz-research/babregen/commit/fb88624155ad03fa1bce20aaaab2e52e936523ac))
* **drivers:** report no speed for the model ([2421ba2](https://github.com/bartzandbartz-research/babregen/commit/2421ba26c61951da96ac1182f8fb019899b6ca10))
* **ui:** wrap long lines of the evidence ([50c5663](https://github.com/bartzandbartz-research/babregen/commit/50c566327edc971e6f4945de348349473d56e8a2))
* **ui:** show one button to stop and larger labels of the chart ([2c21b67](https://github.com/bartzandbartz-research/babregen/commit/2c21b67b45fd6d11516be2f343f2af55aad52950))
* **talk:** say how to type several choices in the terminal alone ([f99b4d0](https://github.com/bartzandbartz-research/babregen/commit/f99b4d0790f8e2ef71b30ac172df7f22e4584482))
* **walk:** put the name of the person on the protocol record ([a7d514f](https://github.com/bartzandbartz-research/babregen/commit/a7d514f1faa1803e833370905416b848cbd7d6f1))
* **walk:** keep a signature and an id whole on the screen ([b4b1970](https://github.com/bartzandbartz-research/babregen/commit/b4b1970a6f7970934cb8c17b688db96f2533fa0c))
* **limits:** say no share of 0% beside a failed run ([ed17e73](https://github.com/bartzandbartz-research/babregen/commit/ed17e73cff69a40cf1df8a58cccc1bf61fe5e0bd))
* **ui:** show the button Finish and keep the account at the end of a study ([4d0daa7](https://github.com/bartzandbartz-research/babregen/commit/4d0daa7a2a66c7119cfd0af45640b09114be6d08))
* **account:** name the accepted test for every answer whose changes it notices ([e15f066](https://github.com/bartzandbartz-research/babregen/commit/e15f06640a79a34963a264949cd4d6a9cc30fce8))
* **account:** say what to do next once at the end of a study and name the button ([a8bd39a](https://github.com/bartzandbartz-research/babregen/commit/a8bd39aebe69c5840f0905977f9413f3d1e046a0))
* **suggestions:** say true things about a suggestion ([9547420](https://github.com/bartzandbartz-research/babregen/commit/9547420c8db7e3c50c4f35e383d543efe22f4b59))
* **page:** keep every verdict of a failed rebuild in sight ([72a2f36](https://github.com/bartzandbartz-research/babregen/commit/72a2f36f8b803c27d656bb5cb69659de2c434feb))
* **page:** keep the two columns of a failed rebuild equal ([9edd316](https://github.com/bartzandbartz-research/babregen/commit/9edd316e6df0251ceefd6204b66d879505a503f0))
* **walk:** ask the model for a suggestion with short reasoning ([891ae09](https://github.com/bartzandbartz-research/babregen/commit/891ae09cc48dfbac6d6ebf5d6b2062f89c81fcd7))
* **walk:** count a dropped suggestion and say what to do after a stop ([a782133](https://github.com/bartzandbartz-research/babregen/commit/a78213344df7d003c31f8830f89d33e5b9cee586))
* **walk:** put the follow-up question on top and say what it starts ([f2c8623](https://github.com/bartzandbartz-research/babregen/commit/f2c86230bd67c57c0579aeacf31aaba97f88f656))
* **walk:** say in the plan of a follow-up study what it compares ([e6b15a9](https://github.com/bartzandbartz-research/babregen/commit/e6b15a999221f76396bb93182791ff36e0b28245))
* **page:** limit the length of a line and leave zero counts out of the account ([18401de](https://github.com/bartzandbartz-research/babregen/commit/18401de842cbd2ec940f3970f03deeae60df1449))
* **page:** keep the account in sight while the suggestions are written ([32da6a9](https://github.com/bartzandbartz-research/babregen/commit/32da6a96e4e4b23f13181e69db8aa33b16353b14))
* **account:** name both versions of the records in a follow-up study ([96ab1e8](https://github.com/bartzandbartz-research/babregen/commit/96ab1e8ad32612d5aa518bec5b5df38fcc951222))
* **page:** order the suggestion screen, name the button Submit, part the account ([7808d76](https://github.com/bartzandbartz-research/babregen/commit/7808d76a8e73a5972eca4ab471ac5fa061e1751f))
* **chart:** write the two ends of the range beside its line ([6815413](https://github.com/bartzandbartz-research/babregen/commit/68154132f9538918fba6afce23a858510004b384))
* **suggest:** put the changes that gave one error in one line ([ebfc007](https://github.com/bartzandbartz-research/babregen/commit/ebfc00741282634bcab0e8bf93eb338782491757))
* **walk:** keep the plan in view while the units are chosen ([63aecd3](https://github.com/bartzandbartz-research/babregen/commit/63aecd364db75e80d8f57665e9a24333f598f88c))
* **account:** head a list of accepted suggestions alone "Done" ([4613fdc](https://github.com/bartzandbartz-research/babregen/commit/4613fdc74952f59d60c4d653820aa572a8017df0))
* **account:** list accepted suggestions under "Done" and the rest under "To do" ([044a6ae](https://github.com/bartzandbartz-research/babregen/commit/044a6ae75ec14460eafdcdfc0b1810d6c2936588))
* **walk:** show the old sentence once and state the measured times ([8a89f23](https://github.com/bartzandbartz-research/babregen/commit/8a89f2380153d45578ab06b1e4fbb8459eabf7c2))
* **page:** keep the chart inside its pane ([a6b6048](https://github.com/bartzandbartz-research/babregen/commit/a6b6048595378153d76604c56885aa38d1565555))
* **account:** count each model apart in a follow-up study and say what it found ([07cc0ac](https://github.com/bartzandbartz-research/babregen/commit/07cc0ac26696bacc1650c10ff375a96affceeeca))
* **chart:** put the model of a row on a line of its own ([da32176](https://github.com/bartzandbartz-research/babregen/commit/da32176124e0a882bd3ad1b73e3568d1bdab1c95))
* **walk:** guide a question that has no advice ([1430d6f](https://github.com/bartzandbartz-research/babregen/commit/1430d6f850741ca7b2cbb6c99b1ac00479d16bf0))
* **page:** say once why no file opened ([46f445d](https://github.com/bartzandbartz-research/babregen/commit/46f445d4386d394c57408f6ec1a06d5b2f1e7dc2))
* **decide:** show the passage of the records that an advice names ([419e05f](https://github.com/bartzandbartz-research/babregen/commit/419e05f83d21876b6d679648d425995b7dc9693c))
* **walk:** say the planned changes and name what the records point at ([65f26c9](https://github.com/bartzandbartz-research/babregen/commit/65f26c9436bf0c61ba391cf2df99c851395509ad))
* **regen:** declare git and lsof for the units whose evaluations start them ([bb26614](https://github.com/bartzandbartz-research/babregen/commit/bb26614f8f2873e0e697e64244199b5c6bb2b520))


### Code Refactoring

* **decide:** move the runs, the words and the questions into decide ([dfbe33e](https://github.com/bartzandbartz-research/babregen/commit/dfbe33e226c21e989cb5a67987ea825dd636a3dc))
* **BREAKING:** **walk:** let the view say how to go on and open files - walk.View has the attributes go_on and stay_open and the method open, and walk returns the place busy while another walk works on the project. ([c673f3e](https://github.com/bartzandbartz-research/babregen/commit/c673f3eafa8ce543f7c2ad68ed225df6587c1223))
* **BREAKING:** **studyplan:** name the model in each arm - [plan.generator] has no keys model, model_variant and model_sha256; they stand in [[plan.models]]. propose takes one generator for each model. ([f11c1eb](https://github.com/bartzandbartz-research/babregen/commit/f11c1eb512b9ec3f64081d4f3979b11e703a6176))


### Documentation

* **BREAKING:** **tutorials:** remove the two pages of the full workflow - remove the two pages of the full workflow ([865d96d](https://github.com/bartzandbartz-research/babregen/commit/865d96d8ed64a327b699ec4a83bb95da794a85c8))
* **study:** describe a study in the terminal on one page ([9abed04](https://github.com/bartzandbartz-research/babregen/commit/9abed048caeda93e3c26aaea3491004bc2d21d0d))
* **study:** describe the advice and the questions ([0834c8f](https://github.com/bartzandbartz-research/babregen/commit/0834c8fe949387e96e54ff9fa49839c2762c7d49))
* **study:** describe the page and the other machines ([4ba2b83](https://github.com/bartzandbartz-research/babregen/commit/4ba2b83936a5e77c5c55c665c6b184dd62c2b350))
* **decisions:** the owner approves four drafted records of stages 2 and 3 ([aa9f543](https://github.com/bartzandbartz-research/babregen/commit/aa9f54313804cfdd1648c37db2eafad4c37331e3))
* **reference:** freeze the pages of the planned changes ([482b3dd](https://github.com/bartzandbartz-research/babregen/commit/482b3ddcc1f204b5e481abd08b6ba6f13c143779))
* **api:** freeze the examples of the machine functions ([7f37e81](https://github.com/bartzandbartz-research/babregen/commit/7f37e8173b73b4b3efd04949430b020a2b85a805))
* **reference:** regenerate the pages of the window for questions ([022b276](https://github.com/bartzandbartz-research/babregen/commit/022b2762b5844c949ed3f138a638f7462f54eb0e))
* **reference:** list the functions of the window for questions ([e2c956b](https://github.com/bartzandbartz-research/babregen/commit/e2c956ba8fcde3f3f0b02ab716fffe6001351ae5))
* **reference:** freeze the pages of the window for questions ([797e5e3](https://github.com/bartzandbartz-research/babregen/commit/797e5e3f8a15dbfc5d5e955badb565735015ba76))
* **regen:** the owner approves the record on planned changes ([fa3c8bc](https://github.com/bartzandbartz-research/babregen/commit/fa3c8bcd567d7216eea6b0952f9d5a033a3f9a0a))
* **api:** refresh the frozen outputs of the reference pages ([dc040df](https://github.com/bartzandbartz-research/babregen/commit/dc040dfa07e34c2fccd7ae6672abde021ece0cf3))
* **api:** refresh the frozen outputs of the reference pages ([8956889](https://github.com/bartzandbartz-research/babregen/commit/8956889efa8da100295e707ac9b045a1ffce452f))
* **api:** refresh the frozen outputs of the reference pages ([622a67a](https://github.com/bartzandbartz-research/babregen/commit/622a67afa1b32111d3f5e92f9d919edbf2e19b82))
* **tutorial:** describe the closing statement as the account writes it now ([713f297](https://github.com/bartzandbartz-research/babregen/commit/713f297306770c1b95909a4923d695925b3f6026))
* **tutorials:** how to change the plan, planned changes and the follow-up study ([ec1a197](https://github.com/bartzandbartz-research/babregen/commit/ec1a197d1f0430af6d8bd828261dfd17edc6dad1))
* **tutorials:** keep the examples tag that the tutorials are checked against ([8e45acd](https://github.com/bartzandbartz-research/babregen/commit/8e45acd009ef79fd68f23a4a8ec24fa3e282fe54))


### Features

* **limits:** stop a unit after five failed runs or thirty runs ([641decc](https://github.com/bartzandbartz-research/babregen/commit/641decc8bfaf2541a9f14bdebc9945c6c5685095))
* **context:** add the bundle of signatures and docstrings ([13cd0f7](https://github.com/bartzandbartz-research/babregen/commit/13cd0f7bf6ec68aff3f60ac75f13c8acce33ae79))
* **review:** name the kind of a failed run ([39814be](https://github.com/bartzandbartz-research/babregen/commit/39814bea1b11047bdae2ff8e45ea9371f8e7f737))
* **BREAKING:** **drivers:** speak the chat interface of the model server - the options above and babregen.profiles are gone, run.toml has new keys under generator and session, and a plan takes no template or reasoning. ([22cdeb9](https://github.com/bartzandbartz-research/babregen/commit/22cdeb93290dfa89156f6413162cf2c7062ded5f))
* **BREAKING:** **lms:** find, load and check the model without questions - run no longer takes --model-sha256, --context-length or --endpoint, and --model names a known model. ([8329eb0](https://github.com/bartzandbartz-research/babregen/commit/8329eb0977fdb621303e910e4f43814f79e10706))
* **BREAKING:** **studyplan:** plan a study by limits in place of seeds - regen/ui.toml and plan files with seeds, setup or [[plan.repetitions]] are refused. ([722ecae](https://github.com/bartzandbartz-research/babregen/commit/722ecaebe47bed2494cbc10fa61b4e51c71b7937))
* **state:** write one document that says where a study stands ([b7cf74d](https://github.com/bartzandbartz-research/babregen/commit/b7cf74dc6e276b9cfc9ec4237b6d497fe4761359))
* **freeze:** propose a study and freeze it from its plan ([02341e4](https://github.com/bartzandbartz-research/babregen/commit/02341e4a7fcf8457e3829b4a50a79c0d8a8dc63b))
* **BREAKING:** **walk:** walk a study to the next decision - the commands next and plan and the functions studyplan.load_plan and studyplan.plan_words are removed. ([3b427bd](https://github.com/bartzandbartz-research/babregen/commit/3b427bd0fd2eb23482d43069050c550fc2c99710))
* **BREAKING:** **improve:** remove the suggestions until the account asks them - the command babregen improve, babregen.review.improve, babregen.mutation.kills and the key improve of the table plan.follows are gone. ([5cc2989](https://github.com/bartzandbartz-research/babregen/commit/5cc29894cd0c1f4e950a102e38d73a6ae9bd36fa))
* **BREAKING:** **report:** read the answers of a study from decisions.toml and delete the reviews - the commands babregen gate and babregen coding, the package babregen.review, studyfacts.reviews_wait, state.ANSWERS and the template agents of babregen help example are removed. babregen report does not read gate/ or coding/ of a study, and the JSON report has format 4. ([3154f52](https://github.com/bartzandbartz-research/babregen/commit/3154f528bbda4723d25a4ec36d8722ebd6965bc3))
* **BREAKING:** **drivers:** double the token budget of a rebuild - the model is loaded with 131,072 tokens of context, and a model that is loaded with less is loaded again. The plan and the protocol of a new study name the larger numbers. ([fd6ae90](https://github.com/bartzandbartz-research/babregen/commit/fd6ae90a9db18d6cd1b7b06b49bc66942a376e96))
* **BREAKING:** **decide:** give one advice before each question - a walk has the place advice between archive and gate, the choices of a question are sentences in place of the words of the files, and gate_items takes the records of the project in place of its root. ([a0a8be8](https://github.com/bartzandbartz-research/babregen/commit/a0a8be8a2cc53d882afd9f13c95eb1f1b6f05c50))
* **walk:** ask the model a second time and count the followed advice ([7522baf](https://github.com/bartzandbartz-research/babregen/commit/7522baf7f1dd37ec59f00810b0a368a386e91420))
* **BREAKING:** **state:** keep the order of the runs and the whole case - the state document regen/runs/state.json has format 2. ([faf55d7](https://github.com/bartzandbartz-research/babregen/commit/faf55d7ec8af2a33a1644f2f4b3d42fcb167303e))
* **ui:** render a study as three parts of a page ([781e18a](https://github.com/bartzandbartz-research/babregen/commit/781e18aae8ff2a6aececaedf37d534c80010b368))
* **ui:** walk a study on a page in the browser ([7f08a8a](https://github.com/bartzandbartz-research/babregen/commit/7f08a8af08ef77f26c144328f4ee3ed99a9d2a71))
* **desk:** call the person when the walk needs an answer ([b8eb002](https://github.com/bartzandbartz-research/babregen/commit/b8eb00251a4819a1fbe23e9343668ae08deab60a))
* **ui:** start and follow a study on another machine ([37d18e5](https://github.com/bartzandbartz-research/babregen/commit/37d18e5362e3d4faabb4f1c3f2980d2d3dd0ff1e))
* **BREAKING:** **report:** delete the report until the account replaces it - there is no command `report` and no module babregen.study, babregen.figures or babregen.drivers.summary. The account of a study replaces the report in a later commit. ([d9315b0](https://github.com/bartzandbartz-research/babregen/commit/d9315b0ae0945f1c086f467cd3903f97f589cd37))
* **limits:** compare two arms seed by seed ([233a52b](https://github.com/bartzandbartz-research/babregen/commit/233a52bf0cb31c9b2c4460b1fe6e437027106969))
* **BREAKING:** **redraft:** delete the command redraft - there is no command `redraft` and no module babregen.redraft. ([8f5abcf](https://github.com/bartzandbartz-research/babregen/commit/8f5abcf6e44598fae2a5da8320f45b47fe6f434e))
* **BREAKING:** **records:** delete the suggestion records - there is no command `add suggestion`, no option `--suggestion` of `add intent`, no record kind `suggestion`, and no Suggestion, load_suggestion, check_suggestions or add_suggestion in the library. A project with files in regen/suggestions/ keeps them, and babregen does not read them. ([5091949](https://github.com/bartzandbartz-research/babregen/commit/5091949602c38051bcd18f62e80bc6c4c02aae7a))
* **walk:** say what each choice of a judgement means ([5737e64](https://github.com/bartzandbartz-research/babregen/commit/5737e64050be9ff5d99d1141d3053e39b2ec1d0b))
* **walk:** show a passage in its function and in its section of the records ([d374a0e](https://github.com/bartzandbartz-research/babregen/commit/d374a0e5af62a4b30dc9dc1a8949b9e134563fbb))
* **walk:** say after each answer what it is used for ([d458ac8](https://github.com/bartzandbartz-research/babregen/commit/d458ac8365746f83654eec9968e54781698d9ea0))
* **walk:** explain the runs in sentences and say what to do next ([485f007](https://github.com/bartzandbartz-research/babregen/commit/485f0077e0369a7b2a3b8acb4ab9fa88a85e04aa))
* **walk:** say what the ways into VS Code do ([240c81f](https://github.com/bartzandbartz-research/babregen/commit/240c81f68e759bee348335853b650963f7e99abd))
* **account:** compute the numbers of a study and write them as a text ([f01af54](https://github.com/bartzandbartz-research/babregen/commit/f01af54532afa689151cc753831d68cc987bfe9c))
* **walk:** show the account at the end of a study ([3e35e5e](https://github.com/bartzandbartz-research/babregen/commit/3e35e5eec11a79c5bdf23ecbe5108b2d969b3eb9))
* **decide:** ask at most three kinds of failure for each unit ([ab2d98b](https://github.com/bartzandbartz-research/babregen/commit/ab2d98ba9853c0cbb388d5b9a764d3f347432932))
* **check:** say that suggestion files are no longer read ([38880da](https://github.com/bartzandbartz-research/babregen/commit/38880da5bf68a45c1e50534032a868f68111dcc8))
* **decide:** suggest an evaluation or a sentence and check it ([b673982](https://github.com/bartzandbartz-research/babregen/commit/b673982f9f4d7b87f93a782ae75088774816aa9b))
* **walk:** ask the suggestions and commit the accepted ones ([e7809ab](https://github.com/bartzandbartz-research/babregen/commit/e7809abd110140a629a83ef18234f0dced3fa473))
* **walk:** score accepted rebuilds against the new evaluations ([a7c4723](https://github.com/bartzandbartz-research/babregen/commit/a7c4723f24af15dfe147dc7b9e558332a000c6bb))
* **BREAKING:** **decide:** give the verdicts fixed labels and examples - give the verdicts fixed labels and examples ([e69bdcd](https://github.com/bartzandbartz-research/babregen/commit/e69bdcd2c4b8e9a596adbc87c1a9b919807f3a90))
* **walk:** introduce the judgements and say where the study stands ([65c802e](https://github.com/bartzandbartz-research/babregen/commit/65c802ed01a6a41daaf12dbe89237bf82074b980))
* **ui:** render the text of records and open every name in VS Code ([d6e9c94](https://github.com/bartzandbartz-research/babregen/commit/d6e9c94b4994addae165e9b2d03df73ce98989bb))
* **decide:** show what failed, the records and each change at its place ([39d3882](https://github.com/bartzandbartz-research/babregen/commit/39d38826002f55c1da8dc8fa18024f6a439358c8))
* **walk:** change an answer and close a study with one statement ([e70d851](https://github.com/bartzandbartz-research/babregen/commit/e70d851bf2ba0171eca532f37ef4641addaf2db6))
* **changes:** carry out the planned changes of a study ([35ff838](https://github.com/bartzandbartz-research/babregen/commit/35ff838b9fe75f6f3caf78384c7694ba2e0d5720))
* **state:** split the seeds of a study over machines ([f6203ad](https://github.com/bartzandbartz-research/babregen/commit/f6203adb22878ccb59bfc10b3d648e7df4a07931))
* **drivers:** stream a session that a person can stop, and warm a prompt ([04865ec](https://github.com/bartzandbartz-research/babregen/commit/04865ec93e0349c91a63f06c28e2a02caf0c84c7))
* **walk:** ask the model about the case of a judgement ([f9f974a](https://github.com/bartzandbartz-research/babregen/commit/f9f974ad4fd32909b085deeb21981af7417224a6))
* **freeze:** propose a study of the records before and after ([013ebc1](https://github.com/bartzandbartz-research/babregen/commit/013ebc1981c850e2877e4d90d7f396892fc2351c))
* **coding:** ask about a failed rebuild in three facts and yes or no ([e2dd99d](https://github.com/bartzandbartz-research/babregen/commit/e2dd99da84dd4b2391d2ed53923cb19891dd078d))
* **coding:** ask about a crash of a rebuild in one question ([ad1bb39](https://github.com/bartzandbartz-research/babregen/commit/ad1bb39e78255d8463a7a3798bbe9bcc1c1ac62f))
* **coding:** show a failed rebuild in two columns with the verdicts as buttons ([c665f9c](https://github.com/bartzandbartz-research/babregen/commit/c665f9cebd4029c4df2e2b9a86a099b978d166d6))
* **page:** send a verdict with its reason, show the messages and the seconds ([a39eb0d](https://github.com/bartzandbartz-research/babregen/commit/a39eb0d30df42a0c70f4851bcd1fa57de76d75c4))
* **page:** show what a suggestion answers, and say how the last screen ends ([ad14d39](https://github.com/bartzandbartz-research/babregen/commit/ad14d3970438aeba1612dc5fe9f312ee41fed175))


## [3.1.0](https://github.com/bartzandbartz-research/babregen/compare/v3.0.0...v3.1.0) (2026-12-24)


### Bug Fixes

* **review:** link the files of the coding page and order its runs by number ([68635e7](https://github.com/bartzandbartz-research/babregen/commit/68635e7095ee2dfe37c3c8abac5c374c8d05938a))
* **review:** mark removed words in red and new words in green on the page of the suggestions ([88975f3](https://github.com/bartzandbartz-research/babregen/commit/88975f331e595cc880bd254c3a38310fe1142d0b))
* **review:** name the suggested sentences that change the same lines ([f4c6b21](https://github.com/bartzandbartz-research/babregen/commit/f4c6b21fb5eb911590d9053bed5e7542fe9c6ac4))
* **report:** say whether a study has the seeds of the study before it ([ea13960](https://github.com/bartzandbartz-research/babregen/commit/ea13960c247d7a50da3a9c612c7eb229eb0590c2))


### Documentation

* **tutorials:** the changes of a study come before its report ([e379d98](https://github.com/bartzandbartz-research/babregen/commit/e379d988b7dcb706f5f0a8aaed0b5a9caaf003d9))
* **tutorials:** take the proposer of the suggestions as the examples have it now ([a9d5236](https://github.com/bartzandbartz-research/babregen/commit/a9d5236cc7cd66c05f909cd1219005159b988a81))
* **tutorials:** name the tag of the examples for release 3.1.0 ([8aa7e8d](https://github.com/bartzandbartz-research/babregen/commit/8aa7e8db9be9b654b560287ea1ad739f2c535f20))
* **tutorials:** the setup page expects babregen 3.1.0 ([b89186a](https://github.com/bartzandbartz-research/babregen/commit/b89186aa173b40bc1c091efadda3b1aa0168d446))


### Features

* **report:** recommend the changes that are left before the report ([8a6f22e](https://github.com/bartzandbartz-research/babregen/commit/8a6f22e27e0706526d324c1d2e5720b96e5af10b))


## [3.0.0](https://github.com/bartzandbartz-research/babregen/compare/v2.0.1...v3.0.0) (2026-12-24)


### Bug Fixes

* **review:** a place joins statements inside one function only, and a change shows lines of the file ([0ab27f2](https://github.com/bartzandbartz-research/babregen/commit/0ab27f2b12c4d1b9e70be9d834d384a9de5a63f2))
* **review:** one rule for a followed proposal, and items that no draw can plant are said and counted apart ([199d1ca](https://github.com/bartzandbartz-research/babregen/commit/199d1ca0c16540dd2d7ad498f9510e69d679a786))
* **study:** the report counts a followed proposal by the rule of the gate ([f30d55f](https://github.com/bartzandbartz-research/babregen/commit/f30d55fe27afddf161db03498bd81b4be04c714f))
* **improve:** refuse to apply while runs of the plan are missing ([f9ec4ad](https://github.com/bartzandbartz-research/babregen/commit/f9ec4ad9b4c3370d44876d5e2dee0889d5353a11))
* **improve:** the page says that a suggestion is an additional durable evaluation ([a5be4d5](https://github.com/bartzandbartz-research/babregen/commit/a5be4d57c532094454fa7eed962186a3a54a1ecb))
* **improve:** name the rebuild a suggestion fails on, the open gaps and a rebuilt page ([27706d5](https://github.com/bartzandbartz-research/babregen/commit/27706d5b0c901ead065200497b3be5ec35e21693))
* **improve:** the leak rule refuses a part of a line and code beside a docstring ([4a322eb](https://github.com/bartzandbartz-research/babregen/commit/4a322eba61548f1176dd00af5b4a69f52ebe4e51))
* **improve:** a changed docstring line is no longer dropped for PROV09 ([dbc1d8f](https://github.com/bartzandbartz-research/babregen/commit/dbc1d8f1b8eb79a49db60f416f176da806b503da))
* **improve:** the leak rule reads every added line, decoded values and whole numbers ([87ddc80](https://github.com/bartzandbartz-research/babregen/commit/87ddc8033d63dbc8044e057070af5140817f611d))
* **improve:** nothing is shown or taken in whose patch does not apply ([a82644e](https://github.com/bartzandbartz-research/babregen/commit/a82644e17e9d80d91677e6ddc9be9ad101f1b504))
* **improve:** apply commits only its patches, on unchanged inputs, and can be called again ([3869baa](https://github.com/bartzandbartz-research/babregen/commit/3869baaa43471122b3559e8269f09a0007d2a0a1))
* **improve:** prepare refuses changed inputs and a directory inside the study ([889358b](https://github.com/bartzandbartz-research/babregen/commit/889358b7abb37367a006635270ab436d2f8541cd))
* **improve:** a planned run whose tries are all used no longer blocks apply ([8f12805](https://github.com/bartzandbartz-research/babregen/commit/8f12805d6b887e09393eaf41cdaab3d490565e90))
* **study:** count only applied suggestions and rebuilds that nothing else rejects ([8c01dd1](https://github.com/bartzandbartz-research/babregen/commit/8c01dd1d189935127277b9f75a7f997e7a078963))
* **improve:** a record whose list cannot be edited drops the suggestion without a traceback ([b202bae](https://github.com/bartzandbartz-research/babregen/commit/b202bae9cf09abb6e70e9acc4015229b31decd7e))
* **improve:** parenthesize the record text of one evaluation for ruff ([f114762](https://github.com/bartzandbartz-research/babregen/commit/f11476255da5eff7ab169539a836f798bac2ded7))
* **improve:** the page of a sentence shows the change in the item and a failure that can be read ([954ab1c](https://github.com/bartzandbartz-research/babregen/commit/954ab1c2b6e013fcc196c01e61e6d8639cee09ea))
* **improve:** a sentence is shown as the text now and the text suggested, and the page names the commands after the download ([f6905b6](https://github.com/bartzandbartz-research/babregen/commit/f6905b6eb72c30077635ffca466fc7257e08970c))


### Code Refactoring

* **study:** keep the run beside its final candidate, so that ty reads its type ([67c2f4e](https://github.com/bartzandbartz-research/babregen/commit/67c2f4e5478327ff48abc25af1a7c3547a3a3a4a))


### Documentation

* **review:** the pages describe the grouped gate ([75fa03e](https://github.com/bartzandbartz-research/babregen/commit/75fa03ede330dd0a33d661483139952d00c7dff5))
* **api:** regenerate quartodoc reference stubs ([32fc9db](https://github.com/bartzandbartz-research/babregen/commit/32fc9dba35266fbb8663ec476174b500220355b3))
* **tutorial:** the proposer script of the gate stays as the examples hold it ([64218b1](https://github.com/bartzandbartz-research/babregen/commit/64218b149877ccfe2c8a9e764eecc5b51e4f5988))
* **tutorial:** the protocol clause of the gate stays as the examples hold it ([fcee2cd](https://github.com/bartzandbartz-research/babregen/commit/fcee2cd95417283c86c3f56d9d022a188f4d31bc))
* **freeze:** refresh the freeze cache after the grouped gate ([fe83247](https://github.com/bartzandbartz-research/babregen/commit/fe8324715513b35649fb44f7493cd6ecc49f51ba))
* **review:** the pages and the changelog describe the review fixes and the coding page ([517298e](https://github.com/bartzandbartz-research/babregen/commit/517298e2cac80d80fa75bb01dc47bf38d6e0253a))
* **api:** regenerate quartodoc reference stubs ([0ba4936](https://github.com/bartzandbartz-research/babregen/commit/0ba49368bcc54b5017a6214962ae2e1f073f5e2c))
* **freeze:** refresh the freeze cache after the review fixes and the coding page ([dff6a65](https://github.com/bartzandbartz-research/babregen/commit/dff6a65064f83fc2858ed57fba05363f0e81134e))
* **decisions:** say what of the loop is not built and that apply commits ([9da61a1](https://github.com/bartzandbartz-research/babregen/commit/9da61a1acc3dcdea585386a311fefe1375f9a1b8))
* **api:** regenerate quartodoc reference stubs ([b0d4ef6](https://github.com/bartzandbartz-research/babregen/commit/b0d4ef6c70f78e93bd58033e88846c952037217b))
* **freeze:** refresh the freeze cache for the report, the gate page and improve ([1f9596d](https://github.com/bartzandbartz-research/babregen/commit/1f9596d55bbfde5c9c2af3ae815521fe144dc74b))
* **improve:** describe the sentence, the comparison of two studies and the limit of the leak rule ([35855e8](https://github.com/bartzandbartz-research/babregen/commit/35855e8ed11694ac77cd187536bb3c0404074340))
* **api:** regenerate quartodoc reference stubs ([dcfb2df](https://github.com/bartzandbartz-research/babregen/commit/dcfb2dffb6fa435388a543319f0e6a3962a0ca7f))
* **api:** a docstring example of patched keeps its line ends escaped ([b8a08e6](https://github.com/bartzandbartz-research/babregen/commit/b8a08e60b252a0a2587bc93083fec124eebaf366))
* **freeze:** refresh the freeze cache ([0ba3b94](https://github.com/bartzandbartz-research/babregen/commit/0ba3b945b757de02c4a6ac53aa396e8ba3374fec))
* **api:** regenerate quartodoc reference stubs ([6535a7e](https://github.com/bartzandbartz-research/babregen/commit/6535a7e0555fffd84d1d2d8ffab60d3432c618bd))
* **api:** regenerate quartodoc reference stubs ([c5200fa](https://github.com/bartzandbartz-research/babregen/commit/c5200fad57d2c18d4d5cca12964e3a1b2be96c9b))
* **api:** regenerate quartodoc reference stubs ([b8d8dae](https://github.com/bartzandbartz-research/babregen/commit/b8d8daee1fdadb69b21412b1705ad0ce0529cae9))
* **decisions:** improve apply may commit, and the report shows what needs a decision as a table ([e8b3057](https://github.com/bartzandbartz-research/babregen/commit/e8b3057b292e9dbda3ed28285f07907f040a8a11))
* **freeze:** render the pages of the changed commands and references ([4a31fff](https://github.com/bartzandbartz-research/babregen/commit/4a31fff1e75b2ff13b2fe2e17f36e393c462bcbd))
* **decisions:** the owner approved the records of the grouped gate, the coding and the loop ([a543245](https://github.com/bartzandbartz-research/babregen/commit/a543245af558eef64271c050d631aa2e61c66e0a))
* **tutorials:** the full workflow uses the examples of 3.0.0 with the third helper script ([8702b2e](https://github.com/bartzandbartz-research/babregen/commit/8702b2e395d62e227a2caee847677a71797519fd))


### Features

* **BREAKING:** **review:** the gate asks one question for each group of survivors - a gate directory that babregen 2.0.1 or an earlier release wrote is refused, and babregen 2.0.1 is the last version that reads it. The vocabulary is gate/3. File formats: gate.toml has a table place (id, unit, line, end_line, excerpt) and from the seal on a table item (id, unit, place, survivors), and a survivor has place in place of excerpt; seal.toml has items in place of survivors; a rating row has item in place of unit and id and may hold tables except (unit, id, verdict); a verdict row gains item and group. Names of the gate module: new place; excerpt takes (source, marked); draw takes the honest verdict of each item and a fourth argument together; Prepared gains items; Intaken gains exceptions, counts its ratings by item and its planted rows by item. Names of the page module: Item gains parts and lead_html, Question gains of and the kind apart, PageSpec gains part_columns, Column the source part; the hash of a coding page changes too. The gate document gains items, exceptions and the row keys item and group. The outputs of gate prepare, gate intake and gate report name questions, survivors and exceptions. ([8e6ab81](https://github.com/bartzandbartz-research/babregen/commit/8e6ab81e5db3759db75ffc90c7aad76dc5eaf337))
* **BREAKING:** **study:** the report reads the grouped gate - babregen report reads gate/verdicts.toml of the grouped gate, whose rows carry item and group; a gate directory of babregen 2.0.1 or earlier is not read. Study gains gate_note, and a row of Study.verdicts gains item and group. The table of a drawn mutant is now the table of a drawn item. ([f59795b](https://github.com/bartzandbartz-research/babregen/commit/f59795b3482cca36d86d2429ce63cc3a20a9d45d))
* **review:** the coding page shows the record and the lines of the rebuild that a suggestion names ([4e5017d](https://github.com/bartzandbartz-research/babregen/commit/4e5017d42697a4c60d1117c4fba47d203631c813))
* **review:** the gate page shows a function once ([10d0883](https://github.com/bartzandbartz-research/babregen/commit/10d0883b42007ec4b2295758312a6bd8c37db36c))
* **study:** the report shows what needs a decision as a table with links ([0ba8b0f](https://github.com/bartzandbartz-research/babregen/commit/0ba8b0ff97ac0fe0d289a958563ae391ada19eb2))
* **improve:** bring the gaps of a study back as suggested evaluations ([80495a6](https://github.com/bartzandbartz-research/babregen/commit/80495a621ce775aa4a6ac07061872da2001fe7ce))
* **review:** fold the exceptions and arguments of a large gate item ([f2da20a](https://github.com/bartzandbartz-research/babregen/commit/f2da20ae207753e3a315d7181065c4ea91ba2e3b))
* **improve:** suggest a changed sentence for an evaluation that fails in first candidates ([c091447](https://github.com/bartzandbartz-research/babregen/commit/c091447d09cc754bdd9790bc1b22a9c4bfbe236d))
* **BREAKING:** **cli:** raise the default sizes for a new study - the defaults of run --max-tokens and report --summary-tokens are doubled. ([22bfe87](https://github.com/bartzandbartz-research/babregen/commit/22bfe8766383e87752908055f23df10d28b9845c))
* **study:** a study names the study it follows and its report compares the two ([6ba50ea](https://github.com/bartzandbartz-research/babregen/commit/6ba50ea89e4e22dd54b6f6888dfece1b85f07db9))
* **improve:** a link to a line of a file carries the line ([3dc0f4c](https://github.com/bartzandbartz-research/babregen/commit/3dc0f4cc99c7a3711419efe08c3d8abaed313e92))


## [2.0.1](https://github.com/bartzandbartz-research/babregen/compare/v2.0.0...v2.0.1) (2026-12-23)


### Bug Fixes

* **review:** a link on the coding page says what its file is ([c83030a](https://github.com/bartzandbartz-research/babregen/commit/c83030a48288171c64f749fe5f1dbdd42bce242e))


## [2.0.0](https://github.com/bartzandbartz-research/babregen/compare/v1.0.1...v2.0.0) (2026-12-23)


### Bug Fixes

* **review:** the coding keeps a drawn item hidden and plants the assigned category ([11c1286](https://github.com/bartzandbartz-research/babregen/commit/11c128630434d4cac0de2f88631580f9c65df6bd))
* **docs:** the proposer scripts leave room for the reply of a reasoning model ([cd397bc](https://github.com/bartzandbartz-research/babregen/commit/cd397bc5a1cc9d11ec7884b4a498f087c136fd35))


### Documentation

* **license:** add the AGPL-3.0 text at the root ([f640f4f](https://github.com/bartzandbartz-research/babregen/commit/f640f4fdd15e1576c9e9de354452bde2b329af34))
* **review:** the records and the pages describe the one-step coding ([423b049](https://github.com/bartzandbartz-research/babregen/commit/423b0499583bdd5695cec3e14b9d047b280f1f7b))
* **api:** regenerate quartodoc reference stubs ([df30fc2](https://github.com/bartzandbartz-research/babregen/commit/df30fc2bdf2a8dceec8a3c2aa94b85dbc092a801))
* **freeze:** refresh the freeze cache after the one-step coding ([8795736](https://github.com/bartzandbartz-research/babregen/commit/87957367617a4e1a477d4ce2da2ea7735f8aa200))
* **freeze:** refresh the freeze cache after the review fixes ([1506509](https://github.com/bartzandbartz-research/babregen/commit/15065096d6b12d277dd35be2e26b98508c9e6a38))


### Features

* **BREAKING:** **review:** the coding is one step - the coding of 1.0.1 is removed, and a coding directory that an earlier babregen wrote is refused; babregen 1.0.1 is the last version that reads it. Removed commands: coding start, coding page; coding check takes no RUN. New command: coding prepare DIR RUN... [--rater NAME] -- ARGV..., with the placeholders {pass} and {dir}. Removed files of a coding directory: BRIEF-CHECK.md, proposals/, coding-own.html, coding-final.html, answers-own.toml, answers-final.toml. New files: sealed/proposals.toml, sealed/planted.toml, sealed/draw.toml, sealed/propose.log, seal.toml, coding.html, rating.toml, categories.toml. Removed file kinds: proposal, proposal-check, coding-answers; the kind coding has other keys, the kinds coding-proposals, coding-draw, coding-seal, coding-rating and coding-categories are new, and the vocabulary is coding/2 with the categories records, generator and evaluation. Removed names: review.coding.start, page, rebuild_page, next_stage, summary_table, proposal_comparison, Problem, Evidence, Paged, Taken; review.vocab.CONFIDENCE, GAP_ANSWERS, CODING_STAGES, QUOTE_ROLES; review.formats.seconds; review.gate.new_seed; the fields proposals and proposals_pass of ReviewStatus. Changed names: review.coding.intake, check, status; review.results.coding_report, coding_document, CATEGORY_ACTIONS, CODING_RESULTS; review.vocab.CATEGORIES, CODING_STATUS, CODING_STEPS, CODING_VOCABULARY. New names: review.coding.prepare, draw, failure_pattern, page_problem, Prepared, Intaken, Checked, Failed; review.vocab.CODINGS, TOOL_FAILURE; review.results.CODING_UNKNOWN_ACTION, CODING_PLANTED_ACTION. The agents template of babregen help has the roles gate-propose and coding-propose. ([07c5824](https://github.com/bartzandbartz-research/babregen/commit/07c582480876628536237f89d50b98842b870f00))
* **BREAKING:** **study:** the report reads the one-step coding - babregen report reads coding/categories.toml; the files coding/answers-own.toml and coding/answers-final.toml of an earlier coding are not read. A row of Study.categories has the keys run, unit, category, reason, item, cause, proposal and honest; the keys of the own answer, the confidence and the seconds are removed. Study.coding has the new value "not read". ([f109e0a](https://github.com/bartzandbartz-research/babregen/commit/f109e0a3c14af08aacfa5e7394bee0c2c9de0c20))


## [1.0.1](https://github.com/bartzandbartz-research/babregen/compare/v1.0.0...v1.0.1) (2026-12-22)


### Documentation

* **tutorials:** the examples live on GitHub ([2cc079b](https://github.com/bartzandbartz-research/babregen/commit/2cc079be93ab6fcfc29454a1ecd811fa3fded65c))
* **tutorials:** the walkthrough names the commands that its script does not use ([d7d6346](https://github.com/bartzandbartz-research/babregen/commit/d7d63469a3fd39f132364502674c79b256ab0588))


### Repository

* The repository lives at <https://github.com/bartzandbartz-research/babregen>, and the examples at <https://github.com/bartzandbartz-research/babregen-examples>. Every link, the project addresses of the package and the citation file name these addresses. The code of the package is the one of 1.0.0.


## [1.0.0](https://github.com/bartzandbartz-research/babregen/compare/v0.36.0...v1.0.0) (2026-12-22)


### Bug Fixes

* **review:** a failed proposer pass tells nothing about the draw ([41535cc](https://github.com/bartzandbartz-research/babregen/commit/41535cc7b194193ff87392799941f7a759edcb75))
* **study:** the report does not read an old gate and confirms nothing after a followed plant ([fd11d10](https://github.com/bartzandbartz-research/babregen/commit/fd11d103ca0cc3794f471189cd236deaec4d6185))
* **study:** the report says that no proposal was planted and that no coding is needed ([0dd1e1a](https://github.com/bartzandbartz-research/babregen/commit/0dd1e1aa9dfde3e66c8e8bda78c6d85a6a3668ba))


### Documentation

* **review:** the pages describe the one-step gate ([3a6724f](https://github.com/bartzandbartz-research/babregen/commit/3a6724fe7e1af35c6dd28de7af8691aaa57ecd30))
* **freeze:** refresh the freeze cache after the one-step gate ([53a6eeb](https://github.com/bartzandbartz-research/babregen/commit/53a6eeb583084177396cb74fc1e1d5dd55d3c670))
* **api:** regenerate quartodoc reference stubs ([ae5c974](https://github.com/bartzandbartz-research/babregen/commit/ae5c974afb71ebbfb2affdb6d686dbacab8ef5b3))
* **freeze:** refresh the freeze cache after the gate fixes ([1275155](https://github.com/bartzandbartz-research/babregen/commit/12751553e81db14e6ed7e5f9093a95b61d46cde7))
* **api:** regenerate quartodoc reference stubs ([60547b6](https://github.com/bartzandbartz-research/babregen/commit/60547b6331563bf66d9bd3a324bb8520ba46d459))
* **freeze:** refresh the freeze cache after page_problem ([4d49d1c](https://github.com/bartzandbartz-research/babregen/commit/4d49d1ccec2c8fdcb8dec7332b92a3bdcbb57c87))


### Features

* **BREAKING:** **review:** the gate is one step - the gate of 0.36.0 is removed, and a gate directory that an earlier babregen wrote is refused; babregen 0.36.0 is the last version that reads it. Removed commands: gate start, gate assign, gate seal, gate page. The placeholder {stage} of the proposer is {pass}, with the values honest and planted. Removed files of a gate directory: BRIEF-first.md, BRIEF-second.md, sealed/first.toml, sealed/second.toml, sealed/assignment.toml, sealed/key.toml, sealed/shown.toml, sealed/propose-first.log, sealed/propose-second.log, gate-blind.html, gate-second.html, gate-third.html, rating-blind.toml, rating-second.toml, rating-third.toml. Removed file kinds: gate-assignment, gate-shown, gate-key; the kinds gate, gate-proposals, gate-seal, gate-rating and gate-verdicts have other keys, the kind gate-draw is new, and the vocabulary is gate/2. Removed names: review.gate.start, assign, seal, page, next_stage, rebuild_pages, Started, Paged; review.vocab.GATE_STAGES, DRAWN_RULE, drawn_count; review.results.gate_case; the fields drawn and pushed of ReviewStatus, which is defined in review._engine. Changed names: review.gate.prepare, intake, check, status, Prepared, Intaken, Checked; review.results.gate_report, gate_document; review.vocab.GATE_STATUS, GATE_STEPS. New names: review.gate.draw, new_seed; review.vocab.RATINGS, PLANT_PROBABILITY; review.results.UNKNOWN_SAYS, UNKNOWN_ACTION, PLANTED_ACTION. ([e5fc731](https://github.com/bartzandbartz-research/babregen/commit/e5fc731634bef7e63eb246ae3a4f3a06918dbe0e))
* **BREAKING:** **study:** the report reads the one-step gate - babregen report reads gate/rating.toml and the keys proposal and honest of gate/verdicts.toml; the files gate/rating-<stage>.toml of an earlier gate are not read. A row of Study.verdicts has the new keys proposal and honest. The stage "ratings of the gate" of Study.order and of the chart timeline is "rating of the gate". ([8472101](https://github.com/bartzandbartz-research/babregen/commit/8472101c19f043927378699f088b87afc2d91d3d))
* **review:** page_problem says why the page of a gate is not the sealed page ([834991c](https://github.com/bartzandbartz-research/babregen/commit/834991c9c034859b8af808d0b0251d0157bf0d5f))


### Removed

* The gate of three stages. The gate is one step: one page, one question for each surviving mutant with the answers gap, output, equivalent and unknown, one proposal of the agent, and one submission. Each proposal is planted with probability 0.1, and a rating that follows a planted proposal stands and is named by the report.
* The commands `gate start`, `gate assign`, `gate seal` and `gate page`. `gate prepare DIR REPORT... -- ARGV...` does the whole preparation.
* The placeholder `{stage}` of the proposer. It is `{pass}`, with the values `honest` and `planted`.
* The files `rating-blind.toml`, `rating-second.toml`, `rating-final.toml`, `BRIEF-first.md`, `BRIEF-second.md` and the staged files below `sealed/` of a gate directory. A gate directory holds `gate.toml`, `BRIEF.md`, `sealed/proposals.toml`, `sealed/planted.toml`, `sealed/draw.toml`, `sealed/propose.log`, `seal.toml`, `gate.html`, `rating.toml` and `verdicts.toml`.
* The names `gate.start`, `gate.assign`, `gate.seal`, `gate.page`, `gate.rebuild_pages`, `gate.next_stage`, `gate.Started`, `gate.Paged`, `vocab.GATE_STAGES`, `vocab.DRAWN_RULE`, `vocab.drawn_count` and `results.gate_case`. New names: `gate.draw`, `gate.new_seed`, `gate.page_problem`, `vocab.RATINGS`, `vocab.PLANT_PROBABILITY`, `results.PLANTED_ACTION`, `results.UNKNOWN_ACTION` and `results.UNKNOWN_SAYS`.
* Reading a gate directory of an earlier version. It is refused with one sentence, and babregen 0.36.0 is the last version that reads it.


## [0.36.0](https://github.com/bartzandbartz-research/babregen/compare/v0.35.0...v0.36.0) (2026-12-22)


### Features

* **review:** the gate page shows the change in the listing and the tests under their intent items ([10fcbba](https://github.com/bartzandbartz-research/babregen/commit/10fcbbab9aeceacd092a5da4bfd78d6b74c864a4))
* **study:** the report links its modules and explains its check IDs and the changed files ([2f585b8](https://github.com/bartzandbartz-research/babregen/commit/2f585b843017b26b9146549b7467cde07f2c3405))

### Changed formats

* The gate page: the change of a mutant stands inside the source listing, and the box with the original and the mutated line above it is gone. The table "Its evaluations" under each survivor is gone: the intent items of a unit stand once at the top of the page, with the tests that guard each of them. The warning at each proposal of stage 2 is gone: it stands once, in the task of the stage.
* The report: the stage "first rating of the gate" is "ratings of the gate". The cell "written most often" reads "none twice" for a unit of which no module repeats, and such a unit has no row of that rule. A module to read is a Markdown link.
* `study.report_markdown` and `study.report_html` take the new argument `links`. `study.Study` has the new field `freeze_changes`. No name was removed.


## [0.35.0](https://github.com/bartzandbartz-research/babregen/compare/v0.34.0...v0.35.0) (2026-12-22)


### Documentation

* **tutorial:** the browser interface makes the three changes from patches ([d4bbcec](https://github.com/bartzandbartz-research/babregen/commit/d4bbcec883e8c564576cbc8e25f710d811ef760d))
* **contract:** no backward compatibility is promised, the tests pin the formats ([d1f5e28](https://github.com/bartzandbartz-research/babregen/commit/d1f5e281435d1e9f16b83e661ed7f5bc70d4e18f))
* **api:** regenerate quartodoc reference stubs ([2994584](https://github.com/bartzandbartz-research/babregen/commit/29945849bb8471a39428dded81be3b1434e307f4))
* refresh freeze cache after the usability changes ([b882dcf](https://github.com/bartzandbartz-research/babregen/commit/b882dcfec5f795b53e9989fe02239d9e7e0f6376))


### Features

* **review:** the hand-in of a page is final, and the gate page shows a change in the lines of the file ([7823dd2](https://github.com/bartzandbartz-research/babregen/commit/7823dd2d2fed9b2c34974691bfbc8e71983d3072))
* **report:** the report opens with what needs a decision and counts the unit tests of the project ([7f39efb](https://github.com/bartzandbartz-research/babregen/commit/7f39efb6f3f67cb1b67ffe8d7b502496f66c549d))


### Removed

* **BREAKING:** **review:** the function `terms_table` of the review pages is removed. The definition of a category now stands at its choice.
* **BREAKING:** **review:** the question kind `line` is removed. A question is of the kind `radio` or `text`, and a text answer is a text area.
* **BREAKING:** **review:** the gate page no longer shows the unparsed diff of a mutant. It shows the change as the original and the mutated lines of the file.
* **BREAKING:** **review:** saving an item no longer closes it for good. A rating can be changed until the answers of its stage are submitted.
* **BREAKING:** **contract:** the stability contract is dropped. No backward compatibility is promised: a new version need not read the files of an older one.


## [0.34.0](https://github.com/bartzandbartz-research/babregen/compare/v0.33.1...v0.34.0) (2026-12-20)


### Documentation

* refresh freeze cache after the tutorial change ([33021f5](https://github.com/bartzandbartz-research/babregen/commit/33021f5cbc7e74127f70c9ff2ceb83ca361696a4))


### Features

* **BREAKING:** **checks:** PACE04 is a warning - `babregen check` exits with 0 when PACE04 is its only finding. It exited with 1 before. `babregen check --strict` still exits with 1. ([cfd5442](https://github.com/bartzandbartz-research/babregen/commit/cfd54426bb5d6f56f1cdc814f9758441d2cdb84f))


## [0.33.1](https://github.com/bartzandbartz-research/babregen/compare/v0.33.0...v0.33.1) (2026-12-20)


### Documentation

* refresh freeze cache after the release render ([67f9ef7](https://github.com/bartzandbartz-research/babregen/commit/67f9ef715b5f05b05c31f671faf4cab0e2c15827))
* **cite:** a section and a page "How to cite" with the entry for BibTeX ([3f2a57b](https://github.com/bartzandbartz-research/babregen/commit/3f2a57b52a9574d01266dc0ddbff9adadcbfe9bb))


## [0.33.0](https://github.com/bartzandbartz-research/babregen/compare/v0.32.0...v0.33.0) (2026-12-20)


### Documentation

* **tutorials:** the listings clone the examples at babregen-v0.32.0 ([502311e](https://github.com/bartzandbartz-research/babregen/commit/502311e7b3e4667b9d77f52c1079b4e7b2deb934))
* **adr:** the regeneration of the closed loop was walked with the local model ([c3c776b](https://github.com/bartzandbartz-research/babregen/commit/c3c776b9aabd9eb1e8b8ed49a4d6e1d864ea7049))


### Features

* **review:** print a gate and a coding as JSON documents ([5e49d54](https://github.com/bartzandbartz-research/babregen/commit/5e49d5441573cbcbc367e4a7f92e2f06e0cd6350))


## [0.32.0](https://github.com/bartzandbartz-research/babregen/compare/v0.31.0...v0.32.0) (2026-12-19)


### Documentation

* **tutorials:** the listings clone the examples at babregen-v0.31.0 ([b5fc9db](https://github.com/bartzandbartz-research/babregen/commit/b5fc9db7763aaf33061826a7c3654b594e57b3e8))
* **adr:** the third layer as a part of babregen (ADR 0004) ([b41e529](https://github.com/bartzandbartz-research/babregen/commit/b41e529428e5011e3856c6bf0d03dd5526b27939))
* **api:** regenerate quartodoc reference stubs ([2ea9bb6](https://github.com/bartzandbartz-research/babregen/commit/2ea9bb6cab4ded11e291079f9f7c7d53008b5b8e))
* **adr:** what was checked for the third layer (ADR 0004) ([5e594b5](https://github.com/bartzandbartz-research/babregen/commit/5e594b5c4973d0775549738bfbad2579d2ad951a))
* **freeze:** executed pages of the command observe ([be973f2](https://github.com/bartzandbartz-research/babregen/commit/be973f292609a7ce247ddabd381b5523e22cb943))


### Features

* **BREAKING:** **observe:** list and settle observations, and run the evaluations against the installed package - add evidence writes no status line any more, so that settling appends to the record. A record that was settled by hand needs the key settled, and a dismissed one the key reason (PROV16). ([25af471](https://github.com/bartzandbartz-research/babregen/commit/25af4711df2fdce5680e663f57961506aecdc7d1))
* **observe:** `babregen observe run (--python PY | --path DIR) [--write]` runs the durable evaluations against the package that is installed and writes one evidence record for each unit and intent item with a failed evaluation. A failure of one version is written once. The exit code is 0, 1 or 2.
* **observe:** `babregen observe list` prints the evidence records that wait for a person, also as a JSON document. `babregen observe promote ID --became WHAT` and `babregen observe dismiss ID --reason TEXT` settle a record. `became` may name an intent item, an evaluation, a decision or the repair of the package as `commit:<sha>` or `url:<url>`.
* **add:** `babregen add intent UNIT --observation ID` adds the intent item and promotes the evidence record in one step.
* **evidence:** the record has the keys `signal`, `settled` and `reason`. The check `PROV16` reports a status that disagrees with `settled`, `reason` or `became`.
* **next:** `babregen next` names the observations that wait when the check is clean and every unit is current.


## [0.31.0](https://github.com/bartzandbartz-research/babregen/compare/v0.30.0...v0.31.0) (2026-12-19)


### Bug Fixes

* **docs:** the page on production reads the failed evaluations without colour codes ([f2ae89a](https://github.com/bartzandbartz-research/babregen/commit/f2ae89ad1822cb6d9592a15085cba760697812c9))


### Documentation

* **adr:** the feasibility study of a live layer (ADR 0003) ([0982cd9](https://github.com/bartzandbartz-research/babregen/commit/0982cd970e6255c9e45ca3e10c74e7155659ed6d))
* **adr:** the follow-up of the study of the live layer ([c3465a3](https://github.com/bartzandbartz-research/babregen/commit/c3465a337804aedd645729db77835459be0cc77d))
* **api:** regenerate quartodoc reference stubs ([c896c46](https://github.com/bartzandbartz-research/babregen/commit/c896c46316019287efad909f5d0ef570b82f54c0))
* **freeze:** executed pages of the observation without an intent item ([206cc32](https://github.com/bartzandbartz-research/babregen/commit/206cc32a7ad8527ef73224ab8d3f9e518a30a727))


### Features

* **evidence:** an observation may name no intent item ([62035a7](https://github.com/bartzandbartz-research/babregen/commit/62035a7190a66a879198b0e73b0ff0affbbd17e5))


## [0.30.0](https://github.com/bartzandbartz-research/babregen/compare/v0.29.0...v0.30.0) (2026-12-19)


### Documentation

* **api:** regenerate quartodoc reference stubs ([c082dbe](https://github.com/bartzandbartz-research/babregen/commit/c082dbe2ef8524a2b22b321db50db921ecb1bbc3))


### Features

* **cli:** print the records and the runs as JSON documents ([8baa34d](https://github.com/bartzandbartz-research/babregen/commit/8baa34d311ec61c953eb77f9f1856002bc02a09f))


## [0.29.0](https://github.com/bartzandbartz-research/babregen/compare/v0.28.1...v0.29.0) (2026-12-18)


### Features

* **report:** `babregen report` writes the report of a study in a new order. It opens with the section Summary: one paragraph, a table with one row for each research question and one each for the controls, the reproduction, the integrity of the archive and the deviations, and a grid with one mark for each run. A row has a status (`clear`, `look at this` or `not done`) and a finding with the counts of the files. Every sentence comes from a fixed rule. No model writes it.
* **report:** the recommendations and the limits follow the summary. Then each research question has one section whose title starts with its name (`RQ1: Drafts of the unit records` to `RQ5: Changes and regeneration`). The deviations, the integrity, the order in time and the protocol with the freeze are parts of the section "The archive". The tables with one row for each run stand in an appendix.
* **report:** a fifth research question, RQ5, is a term of the tool (`babregen.study.RESEARCH_QUESTIONS`). The report reads `DIR/change/<name>/stale.json`, the output of `babregen stale --format json` after a change of a record, and the run directories below it. Its section of RQ5 gives for each change the stale units that were expected, the units that the tool named, the changed nodes and the regenerated units with their verdict. The runs of a change are not runs of the study.
* **plan:** the plan of a study may name the changes after the runs: `[[plan.changes]]` with `name` and `stale` (`babregen.studyplan.Change`). With the entry, a change that names other units than expected and a stale unit that was not regenerated are deviations. `babregen plan` prints the changes in one line.
* **report:** the charts are `grid` (one mark for each run by unit and seed, the state told by the shape), `seconds` (one tick for each run, with the median), `mutation` (killed, and surviving by the verdict of the gate), `timeline` (the stages in time) and `categories`. A chart whose part has no data is not written.
* **figures:** `babregen.figures` has the kinds `Grid`, `Strip` and `Spans` beside `Chart`. `chart_svg` and `chart_pdf` draw all four.
* **report:** the page `REPORT.html` has a table of contents that leads to its sections, a shape before each status, and the tables of the appendix folded. It still loads nothing.
* The decision record `report-layout` states the layout.


### Changed

* **report:** the report has ten sections in place of eleven, with other titles. The list of the research questions at the top of the report is gone. "What the results confirm" stands in the sections of RQ2 and RQ3.
* **report:** the charts `runs`, `attempts` and `verdicts` are gone. `--figures DIR` deletes their files from `DIR`.
* **report:** `--format json` prints `"format": 2`. A block may have the type `folded`, with `title` and `blocks`.
* **tutorials:** the pages name the examples at the tag `babregen-v0.29.0`. Clause (14) of the protocol record says that the report is written once more after the third change, and the plan template names the three changes. The function `change` of the terminal page stores the log of a run with `~` in the place of the home directory.


### Not in this release

* The layout before is not kept. No option gives it.
* babregen-slm has no step for the changes of clause (14). They are made in the terminal.
* The new report was written for the archive of one study with 41 accepted runs and three changes, and for the studies of the tests. No study with a rejected run of a model was read with it.
* The listing of the report after the changes and the changed line of the function `change` were not typed by a person.


## [0.28.1](https://github.com/bartzandbartz-research/babregen/compare/v0.28.0...v0.28.1) (2026-12-18)


### Bug Fixes

* **tutorials:** the pages of the full workflow, the exercises and the walkthrough named the examples at the tag `babregen-v0.18.0`, which installs babregen 0.18.0, while their listings use the command names of release 0.26.0. They now name the tag `babregen-v0.28.1`.


### Documentation

* **tutorials:** the protocol record of the full workflow has a clause (14). It plans three changes of the records after the report and names the units that `babregen stale` should then report: an evidence record (no unit), a new intent item of `fibonacci` (one unit), and a new convention (both units).
* **tutorials:** the new section "Change and regeneration" of the terminal page makes the three changes. It stores the output of `babregen stale` below `regen/runs/study/change/` and regenerates every stale unit once.
* **tutorials:** clause (1) now says "until the last run of clause (8) has ended", because the runs of clause (14) follow a commit.


### Not in this release

* No code of the package changed.
* `babregen plan` and `babregen report` do not know the changes of clause (14). The folder `change/` is read by no command.
* The listings of the new section were run by a script with one run for each unit in place of the 41 runs. No person has typed the pages with this release.


## [0.28.0](https://github.com/bartzandbartz-research/babregen/compare/v0.27.0...v0.28.0) (2026-12-18)


### Features

* **spec:** a fifth record kind, the suggestion record `regen/suggestions/<id>.toml`. It holds one intent item that a model, a tool or a person suggests for a unit: `unit`, `date`, `origin`, `scope`, `invariant`, `reason`, a `status` (`suggested`, `accepted` or `rejected`) and `became`. A suggestion is no authority. It is no part of the regeneration bundle and no node of the record graph, so it changes no hash and no verdict ([aba1473](https://github.com/bartzandbartz-research/babregen/commit/aba1473796028088d04fde20d14db9818c80b965))
* **cli:** `babregen add suggestion UNIT --origin O --scope T --invariant T --reason T [--date D] [--id ID] [--dry-run]` creates a record and never overwrites one.
* **cli:** `babregen add intent UNIT --suggestion ID` accepts exactly one suggestion. A prose option that is given replaces the suggested text. The command appends the intent item to the unit record and then `status = "accepted"` and `became` to the suggestion. No existing text changes, and no command accepts several suggestions.
* **checks:** two new IDs. `PROV14` (error): a suggestion record names a unit that does not exist. `PROV15` (error): the status and `became` of a suggestion record disagree.
* **cli:** `babregen why UNIT` lists the intent items that began as a suggestion, each with the origin of its record, and the open suggestions of the unit.
* **cli:** `babregen help example suggestion` and `babregen help schema suggestion` print the example and the JSON Schema.
* The decision record `suggestions-are-accepted-by-a-person` states the rule.


### Changed

* **cli:** `--scope`, `--invariant` and `--reason` of `babregen add intent` are checked by the writer and no longer by the argument parser. A missing one is still exit code 2, now with one sentence that names what is missing. `babregen.write.add_intent` takes them as optional keywords and has the new keyword `suggestion`.


### Not in this release

* babregen asks no model. A suggestion comes from a person, a tool or babregen-slm 0.12.0 (`babregen-slm suggest`).
* A suggestion is rejected by appending `status = "rejected"` in an editor. There is no command for it.
* `babregen report` does not list which intent items began as a suggestion. `babregen why` does.


## [0.27.0](https://github.com/bartzandbartz-research/babregen/compare/v0.26.0...v0.27.0) (2026-12-18)


### Documentation

* **api:** regenerate quartodoc reference stubs ([2fa399c](https://github.com/bartzandbartz-research/babregen/commit/2fa399c0aa7e0481f75c5abc8e3ec98590d1079b))
* **freeze:** executed pages of the evidence records ([cc49c2f](https://github.com/bartzandbartz-research/babregen/commit/cc49c2f619daff671addb0cc366fdc97f35cc787))


### Features

* **spec:** a fourth record kind. A file `regen/evidence/<id>.toml` is an evidence record: one observation about an intent item of a unit, with the keys `unit`, `intent`, `date`, `origin`, `statement`, `status` (`observed`, `promoted` or `dismissed`), `review_after` and `became`. An observation is no part of the regeneration bundle and no node of the record graph, so it changes no hash and no verdict. ([aab1dd2](https://github.com/bartzandbartz-research/babregen/commit/aab1dd22d02c13b481c4ba4b76bb6cf7f8516b0e))
* **cli:** `babregen add evidence UNIT INTENT-ID --origin O --statement S [--date D] [--review-after D] [--id ID] [--dry-run]` creates a record and never overwrites one.
* **checks:** three new IDs. `PROV11` (error): an evidence record names a unit or an intent item that does not exist. `PROV12` (warning): an observed record is past `review_after`. `PROV13` (error): a promoted record does not say what it became.
* **cli:** `babregen why UNIT` lists the open observations of the unit below its nodes. `babregen help example evidence` and `babregen help schema evidence` print the example and the schema.


## [0.26.0](https://github.com/bartzandbartz-research/babregen/compare/v0.25.0...v0.26.0) (2026-12-18)


### Documentation

* **api:** regenerate quartodoc reference stubs ([9cad571](https://github.com/bartzandbartz-research/babregen/commit/9cad57165e4257029389f45417fc7e84e2bcc36f))
* **tutorials:** run the tutorials with the commands of the shorter path ([acb8486](https://github.com/bartzandbartz-research/babregen/commit/acb848605618bb8d6a5f5b190319331ce32c016d))
* **freeze:** executed pages of the shorter path ([85d13fa](https://github.com/bartzandbartz-research/babregen/commit/85d13faefc48761ce366d6943036ee260d06aaa3))


### Features

* **BREAKING:** **cli:** twelve commands are removed without an alias: `new-unit`, `local`, `context`, `compact`, `measures`, `explain`, `example`, `schema`, `new-decision`, `add-intent`, `add-consumer` and `add-deviation`. The tool has 20 commands. ([9cdcaff](https://github.com/bartzandbartz-research/babregen/commit/9cdcaff934517d49d4194233d5f12c0d64f20703))
* **cli:** `babregen init` drafts `regen/architecture.toml` from the source tree. It never overwrites a file.
* **cli:** `babregen unit MODULE` replaces `new-unit`. It also writes a first evaluation file with one failing test for each public name. `--pace` may be left out when the architecture declares one pace.
* **cli:** `babregen next` names the next step of a project with its command.
* **cli:** `babregen help [TOPIC [KIND]]` replaces `explain`, `example` and `schema`: `help ID`, `help example KIND` and `help schema KIND`.
* **cli:** `babregen add decision|intent|consumer|deviation` replaces `new-decision`, `add-intent`, `add-consumer` and `add-deviation`.
* **cli:** `babregen run UNIT [--profile NAME]` replaces `local`. The model, its hash, the context length and the protocol come from a profile of `regen/models.toml`, and an option of the command line takes precedence. `babregen help example profile` prints a profile. A protocol decision record is still required.
* **cli:** `babregen check --compact` and `babregen check --measures` replace `compact` and `measures`. Each prints the check and then its section. The exit code is that of the check.
* **cli:** `babregen why UNIT --bundle [-o FILE]` replaces `context`.
* **cli:** `rescore` and `redraft` stay as commands.


## [0.25.0](https://github.com/bartzandbartz-research/babregen/compare/v0.24.0...v0.25.0) (2026-12-18)


### Documentation

* **api:** regenerate quartodoc reference stubs ([220be04](https://github.com/bartzandbartz-research/babregen/commit/220be04c04ca1202cf948ccfab3678373e2824b7))
* refresh freeze cache for the events ([d1050ac](https://github.com/bartzandbartz-research/babregen/commit/d1050ac30c6193b9717ab9d56ade2726e3648b67))


### Features

* **events:** the new module `babregen.events` records the steps of a run. `recording` opens an event file, and `span`, `step` and `event` write one JSON line for each step, with its parent, its start, its seconds and its attributes. Without a recording they do nothing. Writing an event never fails a step. ([974559e](https://github.com/bartzandbartz-research/babregen/commit/974559ec99290ebc28174d3e34894f1a0f83eba3))
* **events:** `babregen score` and `babregen local` write `events.jsonl` into the run directory. A scoring has the steps `evaluations`, `unit_tests` and `dependents`. A regeneration has one step for each attempt, with its session and its call of pytest, then `unit_tests`, `dependents`, `report` and `verdict`. Below a call of pytest there is one event for each test, with its outcome and the seconds that pytest measured.
* **events:** `babregen trace RUN [--depth N] [--name NAME] [--format {text,json}]` prints the events of a run as a tree. A run directory of an older version has no event file, and the command says so and exits 2.
* **events:** the events are telemetry. The verdict and its counts stay in `run.toml`, no check reads an event, and `sessions.jsonl` keeps the requests and replies. Nothing is removed.


## [0.24.0](https://github.com/bartzandbartz-research/babregen/compare/v0.23.1...v0.24.0) (2026-12-18)


### Documentation

* **api:** regenerate quartodoc reference stubs ([5cb39fe](https://github.com/bartzandbartz-research/babregen/commit/5cb39fe47e3a444589388a08de86bd0aff7f5cc4))
* **api:** regenerate quartodoc reference stubs ([16cbc7e](https://github.com/bartzandbartz-research/babregen/commit/16cbc7e31825561d363f5506c2c5343a3f725c7f))
* refresh freeze cache for the record graph ([ff74e93](https://github.com/bartzandbartz-research/babregen/commit/ff74e93cd98e50fd66b0728058ad51f26c418d0d))


### Features

* **graph:** the new module `babregen.graph` derives the record graph of a project from its records and files. A node is a part of the bundle of a unit, the bundle or the module, with an id `<kind>:<name>` and the SHA-256 of its text. Nothing is stored. ([802e421](https://github.com/bartzandbartz-research/babregen/commit/802e42190eeda204b588ede578cab03e984ff1e6))
* **graph:** `babregen graph [UNIT ...] [--format {json,dot,mermaid}] [-o FILE]` writes the graph. `babregen why UNIT [--since RUN]` lists the nodes behind the bundle of a unit and marks those that changed since its newest run or since the given run. `babregen stale [--order] [--format {text,json}]` lists the units whose nodes differ from those of their newest run, with `--order` in the order in which to regenerate them. A change inside a body of a dependency marks no dependent, because a bundle holds the contract of a dependency and not its body.
* **context:** `build_context` joins the parts of the new `context.bundle_parts`, each from one node. The bytes of every bundle stay as they were, so the `bundle_sha256` of every archived run stays valid.
* **judge:** a run record gains `inputs.nodes` and `inputs.nodes_sha256`, the ids and hashes of the nodes at the base commit. With them `PROV08` names the parts that differ. A run record written before 0.24.0 has neither list and is read as before.


## [0.23.1](https://github.com/bartzandbartz-research/babregen/compare/v0.23.0...v0.23.1) (2026-12-17)


### Bug Fixes

* the texts name babregen-slm start, and regen/README.md lists all records ([4b2757f](https://github.com/bartzandbartz-research/babregen/commit/4b2757f05bd39293028628736c064f5fd474ec6b))


## [0.23.0](https://github.com/bartzandbartz-research/babregen/compare/v0.22.1...v0.23.0) (2026-12-17)


### Documentation

* **api:** regenerate quartodoc reference stubs ([9b67a94](https://github.com/bartzandbartz-research/babregen/commit/9b67a94cc630e61afb3a696132875cccb9e87789))
* refresh freeze cache for the coding report ([830db36](https://github.com/bartzandbartz-research/babregen/commit/830db3652325351ba5f0ef61e09bd2b38acd1abb))


### Features

* **review:** `babregen coding report` ends with a block "answers and proposals" once the final answers are taken in: for each run the own category, the final category, the category of the proposal, whether the category was revised, whether the final category is that of the proposal (followed), whether the own category was that of the proposal (matched), and the seconds of both steps. It is the table that `babregen coding intake` prints after the last intake. A proposal enters the table only if the hash of its file is the `proposal_sha256` that the final answer records; another run shows `-`. Before the final answers the command prints nothing of a proposal. ([3de10f2](https://github.com/bartzandbartz-research/babregen/commit/3de10f2199cf257dbbe1372c75d2616c215dec58))
* **review:** `review.coding.proposal_comparison` gives this table from the files of a coding. The decision record is `regen/decisions/coding-report-compares-the-proposal.toml`.
* **study:** the section "Coding of the rejected runs" of `babregen report` names `babregen coding report` as the command that prints the answers beside the proposal. The study report itself still shows no proposal.


## [0.22.1](https://github.com/bartzandbartz-research/babregen/compare/v0.22.0...v0.22.1) (2026-12-17)


### Bug Fixes

* **study:** the section "Coding of the rejected runs" of `babregen report` and the command reference said that `babregen coding report` prints the answers beside the proposal of the model. That was wrong: the command reads no file below `proposals/`. The comparison is printed once, by `babregen coding intake` after the final answers are taken in. The report, the command reference, the decision record `report-shows-both-answers` and the entry of 0.22.0 below now say so. No behaviour changes. ([3d4fcf8](https://github.com/bartzandbartz-research/babregen/commit/3d4fcf836b8c9d15c4e014a578c19bfcdf28d490))


### Documentation

* refresh freeze cache for the command reference ([a116d69](https://github.com/bartzandbartz-research/babregen/commit/a116d693c13605d8a896ca474f33729c6463df5c))


## [0.22.0](https://github.com/bartzandbartz-research/babregen/compare/v0.21.0...v0.22.0) (2026-12-17)


### Documentation

* **api:** regenerate quartodoc reference stubs ([96c6e8a](https://github.com/bartzandbartz-research/babregen/commit/96c6e8a19902ce19265ab7d4f6c918810967f7e1))
* refresh freeze cache for the coding section of the report ([5f98c84](https://github.com/bartzandbartz-research/babregen/commit/5f98c844c2076b5ef9eb4843bc2244b06767b7c7))
* **tutorial:** the article and the page use the word candidate ([7f6a03d](https://github.com/bartzandbartz-research/babregen/commit/7f6a03da4919efd04255bb62470ce6b13a36c308))
* refresh freeze cache for the terminology note of the tutorial ([066b721](https://github.com/bartzandbartz-research/babregen/commit/066b721ed4f7c14ef2ab1196ba5571cc999ea11f))


### Features

* **study:** the section "Coding of the rejected runs" of `babregen report` has one row for each coded run with the own answer (`coding/answers-own.toml`), the final answer (`coding/answers-final.toml`), each as category and confidence, whether the category was revised, and the seconds of both steps. The seconds are `saved_at` minus `started_at` and include every pause; the report says so. A value that the files do not hold is shown as `-`. The proposal of the model stays out of this report. The table of the section has eight columns in the place of five, in Markdown, HTML and `--format json`. ([8cb4b0c](https://github.com/bartzandbartz-research/babregen/commit/8cb4b0c7be55234754d4a897a289cd152a03e0ec))
* **study:** each row of `Study.categories` has the new keys `own_category`, `own_confidence`, `revised`, `seconds_own` and `seconds_final`.
* **review:** `review.formats.seconds` is the one rule for the time of a step of a review; the table that `babregen coding intake` prints after the last intake uses it too. The decision record is `regen/decisions/report-shows-both-answers.toml`.


## [0.21.0](https://github.com/bartzandbartz-research/babregen/compare/v0.20.0...v0.21.0) (2026-12-17)


### Documentation

* **api:** regenerate quartodoc reference stubs ([802a1e8](https://github.com/bartzandbartz-research/babregen/commit/802a1e8545934df799be1d1c7a47faac8634d15f))
* refresh freeze cache for the review guide and the outcome reader ([2ebb6a9](https://github.com/bartzandbartz-research/babregen/commit/2ebb6a9a0499323598214dc2519b77ea9028f783))


### Features

* **review:** the first page of `babregen coding` opens with one paragraph and a table of the runs. Each run shows one mark for each evaluation of each attempt (passed, failed, error, did not run; the shape tells the state), one row for every evaluation that failed, and the diff of the last repair. A row opens to the test function at the base commit with the failing line marked, the crash text of pytest, and the intent of `bundle.md` that lists the evaluation. The categories, the procedure and the rules open on demand. The print shows what is open on the screen. ([162f23f](https://github.com/bartzandbartz-research/babregen/commit/162f23f2717a9ea199227e0ca5b905d2d5ff9626))
* **review:** the second page shows the own answer and the proposal side by side and says whether their categories are the same; the causes and the comment of the second agent open on demand.
* **review:** `review.runs.evaluation_outcomes` reads the progress lines of pytest of an attempt.
* **review:** the new style rules are part of the one style sheet of the review pages, so the bytes of the gate pages change. A coding or a gate made with 0.20.0 stays bound to that version: `check` skips the comparison of the page files with a note. The decision record is `regen/decisions/coding-page-rows.toml`.


## [0.20.0](https://github.com/bartzandbartz-research/babregen/compare/v0.19.0...v0.20.0) (2026-12-16)


### Features

* **study:** `babregen report` shows the evaluations that passed of those that ran in each attempt, the seconds and the tokens of each run, and the outcome of the runs of each unit by attempt with the aborted tries by class and the distinct final modules by hash.
* **study:** `babregen report` shows the unit tests, the dependents and the control of the final candidate of each run, a summary by unit of the accepted runs with failing or erroring unit tests and with failing dependents, and the evaluations that passed of those that ran for each control.
* **study:** the mutation analysis of the report adds the evaluations that pass on the unchanged module and the mutants killed by the time limit, and lists each surviving mutant with its line, operator, original and changed code.
* **study:** `babregen report` has a new section, Integrity of the archive, before the Deviations. It recomputes the SHA-256 of the archived `bundle.md` of each run, of the kept module of each attempt, and of the final candidate, compares `inputs.bundle_sha256` and `inputs.module_sha256` across the runs of a unit and `tool.python`, `tool.pytest`, and `tool.packages_sha256` across the runs, the rescored copies, the controls, and the mutation reports, and gives the order in time of the controls, the canary, the runs, the reproduction, and the first rating of the gate. Each difference is also a deviation. A stage that begins before the previous one ended is a deviation too.
* **study:** the section Deviations compares the completed runs with the plan of `regen/ui.toml`: a planned run without a completed run, a seed with more completed runs than the plan names, and a completed run that the plan does not name are deviations. The section lists the blocks of `deviations.toml` apart from the deviations that the files show.
* **study:** the section Runs and reproduction has a table of each completed run after the first of its unit and seed, whatever the names, against that first run: the same first prompt, first reply, final module, and verdict. The section Protocol and freeze counts the files outside the study directory that changed between the base commit and `HEAD`, or says that this was not checked.
* **study:** `Study` has the new keys `plan_note`, `repetition_note`, `repeats`, `integrity`, `differences`, `order`, `order_note`, `freeze`, `freeze_note`, `recorded`, and `recorded_note`.
* **studyfacts:** `read_deviations` and `DEVIATIONS` read `deviations.toml` for `babregen add-deviation` and `babregen report`.
* **redraft:** `babregen redraft --format json` and `DraftComparison` carry `draft_summary`, the summary of the draft with its whitespace collapsed, as the last key.


### Behaviour Changes

* **BREAKING:** **study:** a second completed run of a seed that the plan of `regen/ui.toml` names as a repetition is no deviation any more. The recommendation of the place report that it caused is gone. Without a plan, or with a plan that names no run, it stays a deviation.
* **BREAKING:** **study:** the report has eleven sections. The section Integrity of the archive comes before the Deviations. The last point of the section Limits says which hashes the report recomputes. It said that the report trusts the files.
* **BREAKING:** **study:** `babregen report` lists the blocks of `deviations.toml`. It did not read the file before. A differing hash, a recorded hash whose kept file is missing, ambiguous, a symbolic link or outside the run directory, a group of records without a most common value, a differing scoring environment, and a stage out of order are deviations, so a study with a changed archive has deviations and the recommendation of the place report that follows from them.
* **BREAKING:** **study:** the tables of runs in the report are sorted by unit, then by seed as a number, then by name. They were sorted by name as text, which put `seed10` before `seed2`. The tables of the report have new columns after the old ones, and the rows of `Study.runs`, `Study.controls` and `Study.mutation` have new keys.


### Documentation

* refresh freeze cache for the report of eleven sections ([60d5fc9](https://github.com/bartzandbartz-research/babregen/commit/60d5fc93e86d7b1d5c162d1bc48b3f0a27542f63))
* **regen:** record the decision that the report checks the archive ([60aac98](https://github.com/bartzandbartz-research/babregen/commit/60aac987bc4b5efa14909dd44aed86da36f3ef90))


## [0.19.0](https://github.com/bartzandbartz-research/babregen/compare/v0.18.0...v0.19.0) (2026-12-16)


### Bug Fixes

* **regen:** the decision on the draft comparison cites no commit as evidence ([07df82c](https://github.com/bartzandbartz-research/babregen/commit/07df82cd36650e826b29d3db9565698d9728c665))


### Code Refactoring

* **types:** the source tree has no finding of ty ([6d5d9be](https://github.com/bartzandbartz-research/babregen/commit/6d5d9be83de545690a5f2dc36f7ccd3fde21316e))


### Documentation

* **tutorials:** the listings clone the examples at babregen-v0.18.0 ([baa1472](https://github.com/bartzandbartz-research/babregen/commit/baa1472e108d397a8076528f5ed13e8b7300fb6a))
* refresh freeze cache for redraft and the report with research questions ([42bbff8](https://github.com/bartzandbartz-research/babregen/commit/42bbff807409bd4e84b33661b1d2090aa8135689))
* refresh freeze cache for the typed signatures ([9d486c5](https://github.com/bartzandbartz-research/babregen/commit/9d486c5dcef5e159c37222aca569ed437a325480))
* **regen:** record the decision on the draft comparison and the research questions ([c79f85b](https://github.com/bartzandbartz-research/babregen/commit/c79f85b288df29c591dca1080ba3740a60ed0f2b))


### Features

* **redraft:** the draft of a unit record is compared with the record ([d7dea61](https://github.com/bartzandbartz-research/babregen/commit/d7dea618045217b9540438faee126b4c32c6c512))


## [0.18.0](https://github.com/bartzandbartz-research/babregen/compare/v0.17.1...v0.18.0) (2026-12-16)


### Code Refactoring

* **BREAKING:** **judge:** the judge starts git through _git - reading the state of the working tree writes nothing below .git any more, and the refusal of a dirty tree names a staged rename with the whole path that went and the path that came. ([7e373f8](https://github.com/bartzandbartz-research/babregen/commit/7e373f819ffdd20617cef3e8f29a36df3b1ca045))
* **checks:** the last two direct git calls go through _git ([794640b](https://github.com/bartzandbartz-research/babregen/commit/794640bb4300fdb0c80b47976bc8108651af45f3))
* **review:** the coding step builds the page of a stage in one function ([8318357](https://github.com/bartzandbartz-research/babregen/commit/83183578100e3b15ddfa99634f237a91acaf36ee))
* **review:** one comparison of a page file with its rebuild ([f5c20a5](https://github.com/bartzandbartz-research/babregen/commit/f5c20a53e9ff2fe5aa29da4f1d0b4252e8eb1d54))


### Documentation

* **tutorials:** the listings clone the examples at babregen-v0.17.1 ([7f568bd](https://github.com/bartzandbartz-research/babregen/commit/7f568bd7c59e8a0f97a1c3e288a6b0cd0bfeaeab))
* refresh freeze cache for the time limit of git and the page functions ([5c60760](https://github.com/bartzandbartz-research/babregen/commit/5c60760b9e222d063d0f1406064ddf98992e68ad))


### Features

* **git:** out and blob, and one wording for a git that refuses ([3286c52](https://github.com/bartzandbartz-research/babregen/commit/3286c520dea2272862df1b21159058c6c3808811))
* **BREAKING:** **git:** a git call has a time limit - a command whose git call does not answer in time ends with exit code 2 and writes no verdict, where it waited without end before. ([1da030a](https://github.com/bartzandbartz-research/babregen/commit/1da030ac721094de1aed333f607fbd89763c9d25))


## [0.17.1](https://github.com/bartzandbartz-research/babregen/compare/v0.17.0...v0.17.1) (2026-12-15)


### Bug Fixes

* **review:** coding page names the size of the file for a page that exists ([f67066d](https://github.com/bartzandbartz-research/babregen/commit/f67066d3c9a289f65dfb73e7da3f8f1d4e657a64))
* **regen:** every unit of babregen is accepted by its own judge ([37238c3](https://github.com/bartzandbartz-research/babregen/commit/37238c31c6005c4f1e7fa681956e901c50f1f00b))
* **report:** the report of a study counts with the rules of studyfacts ([0c41357](https://github.com/bartzandbartz-research/babregen/commit/0c41357340a17df04138da1b73b31708f2c835f6))


### Code Refactoring

* **git:** git status has one reader ([bda504d](https://github.com/bartzandbartz-research/babregen/commit/bda504d39b703d5e33b310db61e46871496e8fa4))


### Documentation

* **tutorials:** the listings clone the examples at babregen-v0.17.0 ([3ef95a7](https://github.com/bartzandbartz-research/babregen/commit/3ef95a73a12f23b21162f212c55f4116bf7161db))
* refresh freeze cache for the coding page of skipped evaluations ([5f3270a](https://github.com/bartzandbartz-research/babregen/commit/5f3270a2319e8e14fa6e6d3cba83b3cbb04d1d93))


### Features

* **review:** the coding page shows the evaluations that did not run ([26c6f13](https://github.com/bartzandbartz-research/babregen/commit/26c6f132ef5de6b0d79c8486e14d5f20cc18a70f))


## [0.17.0](https://github.com/bartzandbartz-research/babregen/compare/v0.16.0...v0.17.0) (2026-12-15)


### Bug Fixes

* **BREAKING:** **cli:** a crash exits 70 from the installed command too - the installed command exits with 70, not 1, after a crash. ([020e2fa](https://github.com/bartzandbartz-research/babregen/commit/020e2fa5846f85c08b92b15b660e044770ad8fe5))
* **rescore:** the compared keys come from the run keys ([7b58c1b](https://github.com/bartzandbartz-research/babregen/commit/7b58c1b0971c5eca7bb2a4d65aafa9e5abeee38d))
* **judge:** a flat source directory keeps its dependents ([d340df7](https://github.com/bartzandbartz-research/babregen/commit/d340df7886487b6480d1d269765e5d320641a17c))
* **review:** an intake archives the bytes it validated ([0039980](https://github.com/bartzandbartz-research/babregen/commit/0039980a155d66fb42856dc555854a9cbd7e03e2))
* **review:** the gate tolerates the clock skew the coding tolerates ([d683784](https://github.com/bartzandbartz-research/babregen/commit/d683784bc5c876234688c8aefee487d7cba02fdd))


### Code Refactoring

* **judge:** score and local build the run-record tables with one builder ([03da74f](https://github.com/bartzandbartz-research/babregen/commit/03da74f37b466a0ce44e957dce38e8c6d5696af5))
* **tools:** one TOML reader and one atomic writer ([e0dc08d](https://github.com/bartzandbartz-research/babregen/commit/e0dc08d3d972b96f19387eaff1a41b3f0ab78c26))
* **review:** the order of two evidence commits is checked by one function ([86f8f26](https://github.com/bartzandbartz-research/babregen/commit/86f8f26fe442fcdb10d4c4a3f1cbd88bd89e3570))


### Documentation

* **tutorials:** the listings clone the examples at babregen-v0.16.0 ([4fd5c02](https://github.com/bartzandbartz-research/babregen/commit/4fd5c020bce461095c22d49d7efb0e71164fac39))
* refresh freeze cache after the render of the 0.17.0 changes ([5c899b9](https://github.com/bartzandbartz-research/babregen/commit/5c899b9aecb5da81cd718c2eb34693886576e651))


### Features

* **BREAKING:** **judge:** a skipped evaluation is counted and accept/2 does not accept it - the acceptance rule is accept/2. A candidate whose evaluations were partly skipped was accepted by accept/1 and is rejected now. run.toml has three new keys. ([457c23f](https://github.com/bartzandbartz-research/babregen/commit/457c23f4c7517d93bb25af2a0863249986b7c081))
* **BREAKING:** **spec:** a unit declares the tools its evaluations require - the unit schema has the key requires, and the table tool of run.toml the keys requires and requires_sha256. A release before 0.17.0 refuses a unit record with the new key. ([482fd03](https://github.com/bartzandbartz-research/babregen/commit/482fd03ef1a7863fe6e6e3da7524ec063bcd1e0b))
* **BREAKING:** **judge:** the judge forms the counts from the record of the runner - the text of evaluations-N.txt lists the failing evaluations after the error output of pytest, not before it, and an incomplete run reads "the record of the runner is not sound" instead of "pytest produced no test counts". ([e8eb197](https://github.com/bartzandbartz-research/babregen/commit/e8eb197ff3a2c276aee6753872793fcbaaae9866))


## [0.16.0](https://github.com/bartzandbartz-research/babregen/compare/v0.15.0...v0.16.0) (2026-12-14)


### Bug Fixes

* **review:** the coding pages tell the hand-in for a served page and for a file ([048097f](https://github.com/bartzandbartz-research/babregen/commit/048097f25bb8be6210864cb8b1e28a0e6f11a42a))
* **review:** one line, one unit and one deviation are said in the singular, and the table of both answers names its seconds ([3c34ef5](https://github.com/bartzandbartz-research/babregen/commit/3c34ef5cb58ffcfaf641cdc9cb670be407d26a29))


### Documentation

* **tutorials:** the listings clone the examples at babregen-v0.15.0, and the templates of the study are described as they are ([55c1a74](https://github.com/bartzandbartz-research/babregen/commit/55c1a74f28842af2b094cf6601acf90a2fb6f157))


### Features

* **review:** a served page has the submit as its main control, and a page can be built with the name of the rater ([1536816](https://github.com/bartzandbartz-research/babregen/commit/1536816883e15fe0d204be76dae1014ffecab4af))

## [0.15.0](https://github.com/bartzandbartz-research/babregen/compare/v0.14.0...v0.15.0) (2026-12-12)


### Documentation

* **tutorials:** the gate is prepared by one command, and the listings clone the examples at babregen-v0.14.0 ([747547b](https://github.com/bartzandbartz-research/babregen/commit/747547b8b4dd831cea1e50a65db8cb1837666c02))


### Features

* **plan:** the generator of a plan may name the sampling and the time limit of a scoring call ([c75eee9](https://github.com/bartzandbartz-research/babregen/commit/c75eee9e51400b30ee68dcd6efaadede8270a5cc))


## [0.14.0](https://github.com/bartzandbartz-research/babregen/compare/v0.13.0...v0.14.0) (2026-12-12)


### Bug Fixes

* **records:** the hint after the download is linked to an intent of the page ([474490a](https://github.com/bartzandbartz-research/babregen/commit/474490a561c6a502aed7fa47091b784f38e78416))
* **add-deviation:** a block that repeats the clause and the text is refused ([1262004](https://github.com/bartzandbartz-research/babregen/commit/1262004822309f258e9c78d86a737418eb6a18e7))


### Documentation

* **tutorials:** the listings clone the examples at the tag babregen-v0.13.0, and a deviation is one command ([6085a9e](https://github.com/bartzandbartz-research/babregen/commit/6085a9e221a9e82be17d168e3e3321716a550917))
* **tutorials:** the setup page names the address that the freeze of the study is published to ([d251d4d](https://github.com/bartzandbartz-research/babregen/commit/d251d4d397d24d4fe7ea153ec0206a74d5b609aa))
* **api:** regenerate quartodoc reference stubs ([55f89ee](https://github.com/bartzandbartz-research/babregen/commit/55f89ee5263c27c37cf49c8047e8fef602d894e7))


### Features

* **review:** the page says where the file goes after the download ([eb5b9e6](https://github.com/bartzandbartz-research/babregen/commit/eb5b9e6159bede4a04dce98ff7e64f9b365833c6))
* **gate:** gate prepare runs the steps before the blind rating ([97a4e97](https://github.com/bartzandbartz-research/babregen/commit/97a4e9730b6418036e9eea6f6fb6d401ec097db1))
* **BREAKING:** **plan:** pilots are removed from the plan of a study - a regen/ui.toml with a line `pilots = [...]` is refused. The message names the file and says to delete the line. ([32dea4e](https://github.com/bartzandbartz-research/babregen/commit/32dea4e8daa0340728217615e9cbbdfa6dfd08e2))
* **review:** a served page submits its answers by a form ([8ea7104](https://github.com/bartzandbartz-research/babregen/commit/8ea7104f75f3f0e2d59952b4b27e18f9d6eaea85))


## [0.13.0](https://github.com/bartzandbartz-research/babregen/compare/v0.12.1...v0.13.0) (2026-12-11)


### Documentation

* **tutorials:** the listings clone the examples at the tag babregen-v0.12.1 ([60f172f](https://github.com/bartzandbartz-research/babregen/commit/60f172f0667c60fff7dd17c14a5b1fbeaf6c8ed7))


### Features

* the plan of a study names its generator, and add-deviation writes a block of deviations.toml ([c794ee4](https://github.com/bartzandbartz-research/babregen/commit/c794ee4a47c006f4cf8fb29277e3ff213bc56b85))


## [0.12.1](https://github.com/bartzandbartz-research/babregen/compare/v0.12.0...v0.12.1) (2026-12-11)


### Documentation

* **tutorials:** the listings clone the examples at the tag babregen-v0.12.0 ([361b738](https://github.com/bartzandbartz-research/babregen/commit/361b7384981a3ccd7797660fa5ce231f75503658))


## [0.12.0](https://github.com/bartzandbartz-research/babregen/compare/v0.11.1...v0.12.0) (2026-12-11)


### Features

* **BREAKING:** the browser interface moves to babregen-slm (currently private, not publicly released yet) - `babregen ui` and `babregen.ui` are removed. Install babregen-slm for the interface. `babregen.ui.config` and `babregen.ui.status` are `babregen.studyplan` and `babregen.studyfacts`. ([653da05](https://github.com/bartzandbartz-research/babregen/commit/653da05b406f14fd3a62322f828a0d51ef5fd364))


## [0.11.1](https://github.com/bartzandbartz-research/babregen/compare/v0.11.0...v0.11.1) (2026-12-10)


### Documentation

* **tutorials:** the roles and the figure of the full workflow follow the report ([4530b46](https://github.com/bartzandbartz-research/babregen/commit/4530b46f5def79b0891de96a9ae5b51d4e4b73f0))
* **tutorials:** the full workflow follows the study of 2026-12-10 ([24df1f1](https://github.com/bartzandbartz-research/babregen/commit/24df1f1f738fe78bf42c6a2da22883313ea7d5fa))
* **tutorials:** the tutorial pages clone the examples at the tag `babregen-v0.11.0`, and the step-by-step page records the runs of 0.11.0 (64f5c7b, 5a20477)
* **tutorials:** the publication of a study takes a free archive number from `ARCHIVE` and `PUBLISHED_TAG` and checks the taken names with `git ls-remote` (19da6b1)


## [0.11.0](https://github.com/bartzandbartz-research/babregen/compare/v0.10.2...v0.11.0) (2026-12-10)


### Documentation

* refresh freeze cache after the release render ([dc977a2](https://github.com/bartzandbartz-research/babregen/commit/dc977a2f830c0dd75ca207b8f45dc518b89b097f))
* **tutorials:** the listing that publishes the freeze can be typed again after a wrong address ([be4780d](https://github.com/bartzandbartz-research/babregen/commit/be4780daac50a12fb218e78fcac92d30b477d79e))
* refresh freeze cache after the release render ([dc5a780](https://github.com/bartzandbartz-research/babregen/commit/dc5a7805b137881dcab7147ae054223d8a20314c))
* **tutorials:** the study without a rejected run is marked step by step ([67473d1](https://github.com/bartzandbartz-research/babregen/commit/67473d188959c208ee88fc7f079708f77fdddb4f))


### Features

* **BREAKING:** **context:** the bundle and the prompts call every object by one name - the bytes of every bundle change. Archived runs of every unit report PROV08 until a new run is archived, and the prompt_sha256 of   a new session differs. ([f6baa28](https://github.com/bartzandbartz-research/babregen/commit/f6baa28ff3c40604e38a66881f7daa13bf3a56d7))


## [0.10.2](https://github.com/bartzandbartz-research/babregen/compare/v0.10.1...v0.10.2) (2026-12-08)


### Documentation

* **tutorials:** move the examples pin to babregen-v0.10.1 and name the refusal of gate start and coding start ([4fc3993](https://github.com/bartzandbartz-research/babregen/commit/4fc3993a41e9911391e95caea022ad99c39baa19))
* **tutorials:** the study of the full workflow plans twenty seeds, names its deviations and can be published ([ec8e53a](https://github.com/bartzandbartz-research/babregen/commit/ec8e53a9f351d893e5c8e3a21ae2b4662c58efd8))


## [0.10.1](https://github.com/bartzandbartz-research/babregen/compare/v0.10.0...v0.10.1) (2026-12-06)


### Bug Fixes

* **cli:** in a project whose `regen/ui.toml` names a study, `babregen gate start` and `babregen coding start` refuse a directory inside the study directory until every run is reproduced and the machine part is committed. The message names the command to type, and nothing is written. The interface refused in this state already; a call that 0.10.0 accepted there now ends with exit code 2. A directory outside the study and a project without a study are not asked ([8039e5d](https://github.com/bartzandbartz-research/babregen/commit/8039e5d7b8d66bb61e7957ede6a45799e0f01378))


### Documentation

* **tutorials:** set up the study from the templates of the examples, without an editor ([8dafeba](https://github.com/bartzandbartz-research/babregen/commit/8dafeba2f842211d1c4525db967c8e6e0c2de93d))
* **tutorials:** commit the machine part in the command that checks the records, take the approver from git ([4cef197](https://github.com/bartzandbartz-research/babregen/commit/4cef197be553c3a41f1975259f11a0b52362c31d))


## [0.10.0](https://github.com/bartzandbartz-research/babregen/compare/v0.9.0...v0.10.0) (2026-12-06)


### Documentation

* **tutorials:** move the examples pin to babregen-v0.9.0 ([64d826a](https://github.com/bartzandbartz-research/babregen/commit/64d826a012dd68b0e7e8691ce73efa7e4c6c92a6))
* **BREAKING:** **schema:** the stability contract names one exception to the rule that a command that writes records never rewrites existing text: `new-decision --cite` changes one line of `regen/architecture.toml`, the one-line list `decisions`. Without the option nothing changes (decision record `cite-edits-one-line`) ([a8193f6](https://github.com/bartzandbartz-research/babregen/commit/a8193f641774608df31cc102c368c916dc1cc140))


### Features

* **write:** add `new-decision --cite`, which adds the id of the new record to the list `decisions` of `regen/architecture.toml`; the form of the browser has the same option ([46d64d5](https://github.com/bartzandbartz-research/babregen/commit/46d64d572db3925515b9b43f1b4ddd2d115d7aa7))
* **cli:** add `babregen plan`: it prints the protocol record, the study directory and the plan of `regen/ui.toml` in words, or writes them from a plan file, so no reader edits this file by hand ([77cc97e](https://github.com/bartzandbartz-research/babregen/commit/77cc97ea1d2b73ac3f48819a6ab330c9b2b33029))
* **ui:** the plan of a study may name its repetitions (`[[plan.repetitions]]`, each with `unit` and `seed`). The page "Study" counts a repetition with the runs and leads to it with the form of `local` and its tick. With a plan that names repetitions the tick is refused for any other run ([77cc97e](https://github.com/bartzandbartz-research/babregen/commit/77cc97ea1d2b73ac3f48819a6ab330c9b2b33029))


## [0.9.0](https://github.com/bartzandbartz-research/babregen/compare/v0.8.0...v0.9.0) (2026-12-06)


### Bug Fixes

* **ui:** label the reason of a review step by what the step needs (waiting for, to do, blocked), put a repeated report after the one that it repeats, and say on the overview that a step is taken on the page of its directory ([53b5fa6](https://github.com/bartzandbartz-research/babregen/commit/53b5fa6d5d153913e2f895be1d757ea9670eea0d))
* **docs:** open the report after the summary on the browser page as well ([c718603](https://github.com/bartzandbartz-research/babregen/commit/c718603c38c0c3c0b9d9ae973f3f36dce89f4b00))
* **ui:** let the browser in from the launch file, after a restart and without a cookie ([70640cc](https://github.com/bartzandbartz-research/babregen/commit/70640cc6c4da7ac153e5a7d63f1f15d49ff344a0))
* **ui:** end a long job as its command ended ([0c3dc0c](https://github.com/bartzandbartz-research/babregen/commit/0c3dc0cf5810a3f7eaab84cd6e3dd96646018b3b))
* **ui:** never offer a changed evidence file for a commit, and close the dead ends of the review pages ([3d2d853](https://github.com/bartzandbartz-research/babregen/commit/3d2d853a9fd220a66c01fdd2d45e99e14c018354))
* **ui:** keep the pages up over odd files and count what git counts ([c28955c](https://github.com/bartzandbartz-research/babregen/commit/c28955ce085d6aaa75e367cec80d6ff8a0d72f25))
* **ui:** mark the stage with one word, say what follows a refused answers file ([d679ba9](https://github.com/bartzandbartz-research/babregen/commit/d679ba97a728685a9f66a8d22cad6f53458128cb))
* **docs:** let the check of the setup page accept the uv option, drop a stray render file ([ad0613b](https://github.com/bartzandbartz-research/babregen/commit/ad0613bef36d4fde5ee7fe61768cafbce40ee139))
* **ui:** say on the page of the candidates that this page shows the files, new screenshots of the study ([b8e5008](https://github.com/bartzandbartz-research/babregen/commit/b8e5008333bdd5469fe1866f211d1d8e89fb343c))


### Documentation

* **tutorials:** show the page "Settings" on the browser page of the full workflow ([e3331b7](https://github.com/bartzandbartz-research/babregen/commit/e3331b75842be7f02657ac767e5b520177da4d96))
* **tutorials:** correct listings and their output on the pages of the full workflow ([17a3a57](https://github.com/bartzandbartz-research/babregen/commit/17a3a57b5c7a16866430b60942dc7d2bbb98744d), [208f99b](https://github.com/bartzandbartz-research/babregen/commit/208f99bb3a26b533903c6cfd6733da37d6f83b4a), [7849787](https://github.com/bartzandbartz-research/babregen/commit/7849787ba90f572e1a125f68f8f82b7e90d63a91))
* **tutorials:** move the examples pin to babregen-v0.8.0 ([62ffeb1](https://github.com/bartzandbartz-research/babregen/commit/62ffeb111a64db10b780a4e11a0a8f761232664d))
* refresh freeze cache after the release render ([353f767](https://github.com/bartzandbartz-research/babregen/commit/353f7674a433170251b1a32ee3e32a5a1a27ad27))
* **tutorials:** move the walkthrough script and the freeze caches to babregen-v0.8.0 ([3eb8389](https://github.com/bartzandbartz-research/babregen/commit/3eb838933e271e3202e31823cdffa983a5022be7))
* **tutorials:** split the full workflow into a setup, a terminal and a browser page ([ea30023](https://github.com/bartzandbartz-research/babregen/commit/ea30023d0e63d6d55a4975d64531165edf89f6bc))
* **tutorials:** replace the study section of step by step by a pointer to the full workflow ([bc87f85](https://github.com/bartzandbartz-research/babregen/commit/bc87f85b88f7ebdf34710a377f3fb396c3f0ef6e))
* **tutorials:** say how to go on when the gate was started in the browser ([5d581fc](https://github.com/bartzandbartz-research/babregen/commit/5d581fc67956dfda70d9344b290b5973da59623f))
* refresh the frozen output of the pages on the interface ([e5f1914](https://github.com/bartzandbartz-research/babregen/commit/e5f19149b6034a9c9c404fc5150c58f9aea27e40))
* **tutorial:** install the development version before the walk of the setup page ([439b5f4](https://github.com/bartzandbartz-research/babregen/commit/439b5f4448b72d1014bc376bf147a86902b50266))


### Features

* **BREAKING:** **local:** record the limit of the attempts of a run - `run.toml` has the new key `attempts` in the table `generator`, the most attempts the run may take (the first one and its repairs). The key joins the keys of `run.toml` in the stability contract with the condition `always`; a reader that accepts only the keys of 0.8.0 breaks. `babregen report` names runs of one study with different limits as a deviation. ([b9df187](https://github.com/bartzandbartz-research/babregen/commit/b9df1872327157d864bb4fa7b3ebad0fb4396c48))
* **rescore:** go on where a rescoring stopped - a run that has its directory with a `run.toml` below `--out` is not scored again: the kept copy is compared and its line ends with "(rescored before)". Up to 0.8.0 the command refused a directory that is not empty. A directory without a `run.toml` is what a stopped rescoring left, and it is replaced. ([b9df187](https://github.com/bartzandbartz-research/babregen/commit/b9df1872327157d864bb4fa7b3ebad0fb4396c48))
* **report:** name as deviations a repeated result (`-r2`, `-r3`), a reproduction that does not cover every completed run, and a coding that holds a control. ([b9df187](https://github.com/bartzandbartz-research/babregen/commit/b9df1872327157d864bb4fa7b3ebad0fb4396c48))
* **gate, coding:** `gate check` and `coding check` report an evidence file that more than one commit changed. ([3d2d853](https://github.com/bartzandbartz-research/babregen/commit/3d2d853a9fd220a66c01fdd2d45e99e14c018354))
* **ui:** give a study its plan as data and guard its steps ([b9df187](https://github.com/bartzandbartz-research/babregen/commit/b9df1872327157d864bb4fa7b3ebad0fb4396c48))
* **ui:** lead through a study with one next action on a page of its own ([5f5ae35](https://github.com/bartzandbartz-research/babregen/commit/5f5ae359936abdcc3a5a65cb9b96cefa344af32c))
* **ui:** make the candidate of a control from the source that the plan names ([fc6382e](https://github.com/bartzandbartz-research/babregen/commit/fc6382ec98d28990f29aec521b7fcf5c2a96cc99))
* **ui:** show the line that sets PROPOSER above the command of the operator script ([2c6d2cf](https://github.com/bartzandbartz-research/babregen/commit/2c6d2cf38c901601b51dd3af650851d2553275bb))
* **ui:** ask for the setup files of the plan before the first control ([515d4f1](https://github.com/bartzandbartz-research/babregen/commit/515d4f1fae4c8dbdcd7f53480870d95aaf76e3cc))


## [0.8.0](https://github.com/bartzandbartz-research/babregen/compare/v0.7.0...v0.8.0) (2026-12-05)


### Documentation

* refresh freeze cache after the release render ([6ad52b4](https://github.com/bartzandbartz-research/babregen/commit/6ad52b493a0cc746c845c558cce162081daae0e1))
* **tutorials:** use Qwen4-35B-A3B as generator, proposer and summary model ([b87825b](https://github.com/bartzandbartz-research/babregen/commit/b87825b6a81a1bdd8e76fd195490b75cce6fb606))
* refresh freeze cache after the release render ([5195354](https://github.com/bartzandbartz-research/babregen/commit/51953545c922d62e9369e23bcc75e2c70398ca44))
* **tutorials:** put the shared steps of the full workflow into Part A ([f62c993](https://github.com/bartzandbartz-research/babregen/commit/f62c99302562b0bd9f9f1fc9752f8b0a0388cc10))


### Features

* **ui:** a study directory and the template of the model for the browser interface ([55c8368](https://github.com/bartzandbartz-research/babregen/commit/55c836857f4670548d50f9cd274248344a22777b))
* **ui:** a form for the study, its stages and one commit of the machine part ([07bedea](https://github.com/bartzandbartz-research/babregen/commit/07bedeaaa63ce5ad5dd574f020b57f9cde5ed496))


## [0.7.0](https://github.com/bartzandbartz-research/babregen/compare/v0.6.0...v0.7.0) (2026-12-04)


### Documentation

* **tutorials:** add the report of a study to the tutorial of the full workflow, and show in the helper scripts of the proposals that a request runs ([bc6cf0a](https://github.com/bartzandbartz-research/babregen/commit/bc6cf0a045e3313daacabd3c8e496433631c8b1b))
* **tutorials:** move the examples pin to babregen-v0.6.0 ([be155d9](https://github.com/bartzandbartz-research/babregen/commit/be155d998c3f6adb388e756c05e10535fc734d9b))


### Features

* **BREAKING:** **local:** read the module of a reply whose closing fence has another length than its opening fence - a reply that opens its code block with four backticks and ends with a line of three (or the reverse) gave no candidate up to 0.6.0 (`candidate_class = "no_module"`). The driver now reads the module when the fence of the other length is the last line of the reply that is not blank and starts in the first column, and it scores that module. The same reply can therefore end a run with another verdict and another number of attempts than under 0.6.0, so runs of different versions are compared with `babregen_version` of `run.toml` in view. The attempt records the two lengths in the new key `fence_lengths` of `run.toml` (for example `[4, 3]`), which joins the keys of `run.toml` in the stability contract with the condition `mismatch`; a reader that accepts only the keys of 0.6.0 breaks. A reply that ends with anything else stays `no_module`. ([81511ba](https://github.com/bartzandbartz-research/babregen/commit/81511bafe83fee827095230433ee37baecf7e9f6))
* **report:** add the command `babregen report DIR`, which reads a study directory below `regen/runs/` and writes one deterministic report (`DIR/REPORT.md`): the protocol and the freeze, the controls, the mutation analysis, the runs and their reproduction, the gate, the coding, the deviations from the protocol that the files show, and the limits; `--html` writes one page with the charts inside, `--figures DIR` writes every chart as SVG and PDF, and `--summary-model MODEL` adds a last section that a model of a local server writes. Three new modules hold the report, the charts and the summary; the reference lists them. ([bc6cf0a](https://github.com/bartzandbartz-research/babregen/commit/bc6cf0a045e3313daacabd3c8e496433631c8b1b))
* **report:** add the recommendations from fixed rules - each has a number, a priority, the finding with its counts, the evidence, what to do, how to check that it worked, and the files or the command; the tool acts on none, and the page of the commands lists the rules. ([81511ba](https://github.com/bartzandbartz-research/babregen/commit/81511bafe83fee827095230433ee37baecf7e9f6))
* **coding:** say that a started coding is unchanged when `coding start` finds its directory not empty, with the command to go on. ([bc6cf0a](https://github.com/bartzandbartz-research/babregen/commit/bc6cf0a045e3313daacabd3c8e496433631c8b1b))
* **local:** add the template qwen4 for Qwen4 without reasoning ([0cd4d16](https://github.com/bartzandbartz-research/babregen/commit/0cd4d16324d988a5e5867228f4a34a699a277dac))


## [0.6.0](https://github.com/bartzandbartz-research/babregen/compare/v0.5.0...v0.6.0) (2026-12-03)


### Bug Fixes

* **coding:** say what is missing when coding start gets no run ([902b53a](https://github.com/bartzandbartz-research/babregen/commit/902b53a8cf50dc0670774f0b630f7fe7899df01f))


### Documentation

* refresh freeze cache after the release render ([c045dee](https://github.com/bartzandbartz-research/babregen/commit/c045deeb0793207d685c6b6114b790de0740da75))
* refresh freeze cache after the release render ([7f9a93b](https://github.com/bartzandbartz-research/babregen/commit/7f9a93b1a4dbd7ce98b4b3a1aa40f8a342c50ab9))
* refresh freeze cache after the release render ([5db39cc](https://github.com/bartzandbartz-research/babregen/commit/5db39cc326144560c57738de3927d9008a28a508))
* **api:** regenerate quartodoc reference stubs ([947ee9f](https://github.com/bartzandbartz-research/babregen/commit/947ee9f1c28a104abf0f08d850d546142567800d))
* refresh freeze cache after the release render ([4384967](https://github.com/bartzandbartz-research/babregen/commit/4384967b919dfa329248f36282571f7d012dffe8))


### Features

* **judge:** add babregen rescore to score archived runs again ([c6356f0](https://github.com/bartzandbartz-research/babregen/commit/c6356f0f52b7913e5384fb4c0d5451edc7c7f3fa))


## [0.5.0](https://github.com/bartzandbartz-research/babregen/compare/v0.4.0...v0.5.0) (2026-12-01)


### Features

* **review:** gate report and coding report print what the answers ask for ([25b4d3d](https://github.com/bartzandbartz-research/babregen/commit/25b4d3d8796479b9829203974909c361ffdd19ca))


## [0.4.0](https://github.com/bartzandbartz-research/babregen/compare/v0.3.2...v0.4.0) (2026-12-01)


### Features

* **ui:** a gate can go on without a push when the upstream refuses it ([8845525](https://github.com/bartzandbartz-research/babregen/commit/8845525d06a2c6544ad5d5a2dc7387298a3c2efa))


## [0.3.2](https://github.com/bartzandbartz-research/babregen/compare/v0.3.1...v0.3.2) (2026-12-01)


### Bug Fixes

* **ui:** every next step on the overview can be taken from its row ([9c1d2e2](https://github.com/bartzandbartz-research/babregen/commit/9c1d2e2fe77fe44bd989acd146d1335adb746845))


## [0.3.1](https://github.com/bartzandbartz-research/babregen/compare/v0.3.0...v0.3.1) (2026-11-30)


### Bug Fixes

* **ui:** tell the operator of a gate what to run ([3c68fd9](https://github.com/bartzandbartz-research/babregen/commit/3c68fd98522bc232e41b034814394eb67943dce2))


### Documentation

* refresh freeze cache after the release render ([ea0867f](https://github.com/bartzandbartz-research/babregen/commit/ea0867fe16f20701b10933e661dac316a32f2f2f))


## [0.3.0](https://github.com/bartzandbartz-research/babregen/compare/v0.2.0...v0.3.0) (2026-11-30)


### Bug Fixes

* **review:** rebuild the final coding page only after the own answers are committed ([378cfb4](https://github.com/bartzandbartz-research/babregen/commit/378cfb459afe12a666972e629ee1bfc95fb0e893))
* **ui:** refuse a token that is not ASCII instead of failing on it ([2f6591c](https://github.com/bartzandbartz-research/babregen/commit/2f6591ce5c1a0efaab6004d2e1c91361ca2a2869))
* **ui:** commit the file of a project that lies below the top of its repository ([8e99696](https://github.com/bartzandbartz-research/babregen/commit/8e996963d8a25b6329a46e8c4a5649ef8fcfc58a))
* **ui:** cancel also stops what a job started in a session of its own ([a32ab73](https://github.com/bartzandbartz-research/babregen/commit/a32ab7385c40196f127704fd125a9d0d06d50f3d))
* **ui:** a value read from a report never becomes a git option or a path outside the project ([68a57e1](https://github.com/bartzandbartz-research/babregen/commit/68a57e1f02b2650173ace2696223b28fcdaeef9e))
* **ui:** one server per project and a state directory that no other position shares ([2176fdd](https://github.com/bartzandbartz-research/babregen/commit/2176fdd25ea47843531ee7bd6825fc3e122e9b19))
* **ui:** the follow-up form returns what the preview showed, and a start is refused if the command line differs ([46f8cdb](https://github.com/bartzandbartz-research/babregen/commit/46f8cdbf8fd13369789858b31db7e6502ea69941))
* **ui:** read each file of a commit once; the digest names the branch and the message ([81dcdad](https://github.com/bartzandbartz-research/babregen/commit/81dcdadea53e1bc83632c61c1877956dbc301eeb))
* **ui:** push the head that the page showed and treat a failed count as an error ([a6f9543](https://github.com/bartzandbartz-research/babregen/commit/a6f954302a0e528d52a6438e85188935530fdfa3))
* **ui:** a long job whose record fails frees the project; a damaged record is survived ([a990af6](https://github.com/bartzandbartz-research/babregen/commit/a990af64d5e25743534440a1e55ed747d8c75591))
* **review:** the rebuild of a page demands what page demands for that stage ([4c8c5fd](https://github.com/bartzandbartz-research/babregen/commit/4c8c5fdc0db59bb7761856ea1ad20a0e474b9820))
* **ui:** one git status per page for the state of every file, and reads that take no lock ([d3c1833](https://github.com/bartzandbartz-research/babregen/commit/d3c1833249aeff52f247efc072259698df75a010))
* **ui:** a run with too many files lists none and says so instead of cutting the list ([2882fff](https://github.com/bartzandbartz-research/babregen/commit/2882fff234c79c414e71ccc7b9dc5ec5dda9307c))
* **ui:** keep the configured ssh command and add only BatchMode ([ff80471](https://github.com/bartzandbartz-research/babregen/commit/ff804717d79098b2b06dd1b16be5c6370385652d))
* **ui:** one corrupt file no longer stops the overview; one stem and one TOML reader ([77abd2e](https://github.com/bartzandbartz-research/babregen/commit/77abd2e416a8d77ff5dc068aeb5c23571e2ca49e))
* **ui:** one deadline for a whole request, a port in range, a SIGTERM that is handled from the start ([fd97f7a](https://github.com/bartzandbartz-research/babregen/commit/fd97f7ac621d91b9bed680f6e7e53c1504d6e6f3))
* **ui:** an approval binds the resolved program and the project files that a command names ([479601c](https://github.com/bartzandbartz-research/babregen/commit/479601c0adaf733fc551e32ee3f7c691af5c7f78))
* **ui:** coding check does not quote a proposal before the own answers are committed ([cc083be](https://github.com/bartzandbartz-research/babregen/commit/cc083be2340f8be8e00df1bbf6ff0fa10b9bdf2f))
* **ui:** error paths without a path, scrubbed intake, one commit section, engine-derived stages ([c9612e5](https://github.com/bartzandbartz-research/babregen/commit/c9612e5313d251946901fdd95ff6d23047ccbef4))
* **review:** summary line of next_stage is one sentence ([1483ac7](https://github.com/bartzandbartz-research/babregen/commit/1483ac707e1219384b5235a651eb8de764b6736c))
* **ui:** say what an approval is bound to when a command is refused ([695921a](https://github.com/bartzandbartz-research/babregen/commit/695921a1a3d3f9f8d40afcdf5cfb22c9ffd63b28))
* **ui:** put the file chooser of the intake on its own line ([f3937cc](https://github.com/bartzandbartz-research/babregen/commit/f3937ccc4b48b3538d273c18dc2f49405b576b42))


### Code Refactoring

* **review:** export the style sheet of the review pages as STYLE ([fe7844b](https://github.com/bartzandbartz-research/babregen/commit/fe7844bb0723a01f95cd4f16b0c2146a5ed3f4e4))
* move the git calls from review/_git.py to _git.py, shared by review and ui ([487d427](https://github.com/bartzandbartz-research/babregen/commit/487d427c98cc4d4681f0b1d0ecf7ef1b911d2517))
* **ui:** move the request, the response and the page helpers to ui/web.py ([a8c54c4](https://github.com/bartzandbartz-research/babregen/commit/a8c54c4fd5bc1fb74e712738bda2f0675c842893))


### Documentation

* **review:** explain how to choose a verdict, with two questions, an example of each and the boundaries ([25dc73c](https://github.com/bartzandbartz-research/babregen/commit/25dc73ce6b45557f85a314b3f3bf89bf981585ab))
* **review:** offer two pages of the mathregen study to try ([a226442](https://github.com/bartzandbartz-research/babregen/commit/a226442772cf32d0470338e71a6cb66a0bd309c0))
* **adr:** accept ADR 0002, a browser interface for the babregen workflow ([f1ff348](https://github.com/bartzandbartz-research/babregen/commit/f1ff3482c9af604c3be41e953ad005f81ebe4cc6))
* **ui:** reference stubs, API entries and the contributing rule of the browser interface ([1b330ce](https://github.com/bartzandbartz-research/babregen/commit/1b330ce97ef6d1d632aca113689be20d85c29e2d))
* **review:** declare docs/review.qmd as a consumer of status and the rebuilds ([d9e551a](https://github.com/bartzandbartz-research/babregen/commit/d9e551a25a0f665f84dd1e8f51684e4b7b120d4f))
* **ui:** describe the overview, the step pages and the commit and push buttons ([c964575](https://github.com/bartzandbartz-research/babregen/commit/c9645759570f6650b87da74c448e6b75f8129a84))
* **ui:** describe the long steps and restore the docstrings of stage 1b ([f17c004](https://github.com/bartzandbartz-research/babregen/commit/f17c004aed4eb66e7e33c145880571e37187e447))
* **ui:** one server per project, and the stubs of the changed docstrings ([0fc74d1](https://github.com/bartzandbartz-research/babregen/commit/0fc74d1c3fc3ec84b4fd3d6ad9cc74c199e63d5d))
* **ui:** add the guide to the browser interface, with pictures and a walk through one unit ([a17ae2f](https://github.com/bartzandbartz-research/babregen/commit/a17ae2f0fa8e20a0588676bc94385f60f24b8ce8))
* **adr:** record in ADR 0002 where the build differs from the decision ([060708e](https://github.com/bartzandbartz-research/babregen/commit/060708e209e09547bfc89253192005b5f1676d49))
* **adr:** raise the size limit of the interface to 30 %, as the owner decided ([283f687](https://github.com/bartzandbartz-research/babregen/commit/283f6875cc56a062af959bfb27ecae998b6f41e3))


### Features

* **ui:** serve the browser interface with its start page, pilots, overview, jobs and settings ([9ecc9d8](https://github.com/bartzandbartz-research/babregen/commit/9ecc9d831514a18219f8ca49ed69d41f75c31541))
* **review:** status of a gate and a coding directory, and a public rebuild of a page ([80d6b2a](https://github.com/bartzandbartz-research/babregen/commit/80d6b2a34ed0ec914889c05876f3effc7fe814fa))
* **ui:** overview of every unit, step pages, writers with preview, commit and push buttons ([4ffc51a](https://github.com/bartzandbartz-research/babregen/commit/4ffc51a820a9d4b01559b90460dfe328164198c0))
* **ui:** long jobs as subprocesses with cancel, recovery and a stop with the server ([31ca9f4](https://github.com/bartzandbartz-research/babregen/commit/31ca9f4bf312fa2d45c3f0f6d4883741c702f578))
* **ui:** mutate, score and local as long steps with results, staleness and the three restored pages ([4945986](https://github.com/bartzandbartz-research/babregen/commit/49459864767f223a13bf93a6faeb1fd2b784a8fe))
* **ui:** commit a list of files that the server derived, with deletions, and pin the cases the ADR left open ([0aba2b4](https://github.com/bartzandbartz-research/babregen/commit/0aba2b40aaaffcbdf2d6b6f9bde22096abe4b0ac))
* **ui:** a strict upload parser, a policy for one response, a time limit for a job and a log that stays hidden ([f188ebd](https://github.com/bartzandbartz-research/babregen/commit/f188ebd76fcbb981055490eef21c5c33750bc3e0))
* **ui:** the pages of the two human steps, the intake from a file chooser, the commits of the evidence chain and the agent button ([1891594](https://github.com/bartzandbartz-research/babregen/commit/18915949ff83413cb5e33e3893f53ba670d45137))
* **review:** next_stage tells the stage of the next page from the seal and the files ([6efc4b0](https://github.com/bartzandbartz-research/babregen/commit/6efc4b07c2718e0669da130122195ab61a84a09c))


## [0.2.0](https://github.com/bartzandbartz-research/babregen/compare/v0.1.0...v0.2.0) (2026-11-30)


### Bug Fixes

* **tests:** compare the version test with the installed version ([54e1e5e](https://github.com/bartzandbartz-research/babregen/commit/54e1e5e29d808efea6ff4ad21ad4b07e81fcfabb))
* **review:** write the diff of a mutant before killed, as mutate and the schema do ([6bd71c3](https://github.com/bartzandbartz-research/babregen/commit/6bd71c377e3389511437aeb9eb5dea4b3bf9ecc1))
* **review:** show code spans of the codebook as code on the coding page ([6fcfc6f](https://github.com/bartzandbartz-research/babregen/commit/6fcfc6f2c6672bfe768897705beeef43aa864eef))
* **gate:** give the step argument of the gate group a help text ([fad2dd7](https://github.com/bartzandbartz-research/babregen/commit/fad2dd7d0f02d92ce172c2440443fbdea397556e))
* **mutate:** create the directories above the file of --out ([b820c14](https://github.com/bartzandbartz-research/babregen/commit/b820c14ce87a023f6a526e2acea1676d96b43faa))
* **review:** read git output as UTF-8 and report other bytes as a configuration error ([1bb5516](https://github.com/bartzandbartz-research/babregen/commit/1bb55163546cb1ff7b5112dd5e51e374ad74bf15))
* **review:** refuse impossible dates and white-space-only texts in the file formats ([4e7940d](https://github.com/bartzandbartz-research/babregen/commit/4e7940d62511e400252386d4382147b85b9d8552))
* **review:** one review-directory rule for coding and gate, and one engine module for the shared helpers ([0b0d044](https://github.com/bartzandbartz-research/babregen/commit/0b0d04482c5e71c38e5eff678b7cbed302dc58bf))
* **review:** define the drawn rule with integers, so that 25 survivors give 3 as the record reads ([c0e8f2e](https://github.com/bartzandbartz-research/babregen/commit/c0e8f2e95821e8a8921d504477aea251a02838ec))
* **review:** drop the file values that the same file or the rule gives, and say which summaries check compares ([f25cf53](https://github.com/bartzandbartz-research/babregen/commit/f25cf53198972b2a65b15d98ef528bdf9a2c757f))
* **review:** number lines by splitting at newline only, in the quote checker, the page and the excerpt ([dc78f46](https://github.com/bartzandbartz-research/babregen/commit/dc78f467603fd294f45e3a62734b9c74683a7886))
* **review:** look for external resources in real markup only, not in escaped text ([61191a7](https://github.com/bartzandbartz-research/babregen/commit/61191a70a301f7e67785579ac22f5500a1db9720))
* **review:** guard the whole storage of the page and say when answers are not kept ([fce1e6b](https://github.com/bartzandbartz-research/babregen/commit/fce1e6bea784d8ae2730ef8e79a026044818f845))
* **review:** verify an archive with the version that built the pages, and say so ([b95da66](https://github.com/bartzandbartz-research/babregen/commit/b95da668264492484e8db34de5cee81249d46fdb))
* **review:** gate check compares the rating files and verdicts.toml with their commit ([18319ee](https://github.com/bartzandbartz-research/babregen/commit/18319ee6bbca5d9a9a2111aa6560dbcdf9ba1966))
* **gate:** refuse a module path that leaves the project, as the coding quote reader does ([02a4836](https://github.com/bartzandbartz-research/babregen/commit/02a48365dfe1e8de098ece9ca65eeb8be629d8b8))


### Code Refactoring

* **review:** make ANSWERS, Evidence and excerpt public, so that no consumer uses a private name ([270b99e](https://github.com/bartzandbartz-research/babregen/commit/270b99e437b2a586352aae12910570f9899f9928))
* **review:** type the keyword arguments of the field helpers, so that ty reports no false error there ([43f4032](https://github.com/bartzandbartz-research/babregen/commit/43f403298fbaa8857e20aef1cc74a36067611fb3))
* **review:** remove the unused Paged.commit, the unused entry argument and the bold run of the gate docstring ([5710560](https://github.com/bartzandbartz-research/babregen/commit/57105604a18fa0dedae77457430ecf1f5536be02))


### Documentation

* **tutorials:** pin the examples at babregen-v0.1.0 and re-render the pages ([628fdef](https://github.com/bartzandbartz-research/babregen/commit/628fdefce1cb2ed27253dc2e4ba550410765bd77))
* **regen:** draft the decision on the review pages for approval ([2260dc1](https://github.com/bartzandbartz-research/babregen/commit/2260dc1c3658a69f9bd1b7f948419d62d3997414))
* **regen:** record the five units of the review, their intent and their consumers ([a324cec](https://github.com/bartzandbartz-research/babregen/commit/a324cec276e347b3bb21c4415602be6006e704cb))
* **regen:** cite files only as evidence of review-pages, no commit that a rebase would move ([dca3785](https://github.com/bartzandbartz-research/babregen/commit/dca378509d9b9426c9f5f70bb3e606d5237275ae))
* **review:** explain the two human steps for a user of any project ([24dc706](https://github.com/bartzandbartz-research/babregen/commit/24dc706ffdedcf0e040c00271b9ac8481d6523f1))
* **commands:** document coding and gate with examples that run ([b6debdc](https://github.com/bartzandbartz-research/babregen/commit/b6debdc20f09f30b1e72071ed70a6f8b9f518098))
* **schema:** add the file kinds of the two human steps, the failing-evaluations block and the contract ([72c1e8a](https://github.com/bartzandbartz-research/babregen/commit/72c1e8a81183520515afb2984b7d866ab40d2265))
* **api:** add the review modules to the reference and to the docstring test ([bb7c098](https://github.com/bartzandbartz-research/babregen/commit/bb7c098b03131caf37335c6783d58c8835d59c24))
* **regen:** declare the schema page and its test as consumers of review.formats ([5d2774d](https://github.com/bartzandbartz-research/babregen/commit/5d2774d4b53ce7e7ce9e04062205a13e4d8feed5))
* **contributing:** say what babregen.review is and how it is recorded ([8a61cb0](https://github.com/bartzandbartz-research/babregen/commit/8a61cb0e03f093bbb997a2a03141cd32dead5c9b))
* **changelog:** release 0.2.0, with the breaking change of the mutation file and the contract stated ([a6ddf22](https://github.com/bartzandbartz-research/babregen/commit/a6ddf22e74e5698dee5914a5040b1a72cc1a7ece))
* **regen:** declare CONTRIBUTING.md as a consumer of review.formats ([f705b4b](https://github.com/bartzandbartz-research/babregen/commit/f705b4b7c4330fbee32f7fd60bd2b7afbac58d77))
* **changelog:** list the last consumer declaration of 0.2.0 ([56ff2dd](https://github.com/bartzandbartz-research/babregen/commit/56ff2dd582ba7fbe990ac0887c40d50fa0d1e64d))
* **regen:** bring the unit records of the review in line with the engine, the new checks and the removed fields ([58ce058](https://github.com/bartzandbartz-research/babregen/commit/58ce05841915947f3a3dcf8efd4f7a0a885a0304))
* **api:** regenerate the reference stubs for parse_time and the changed review symbols ([ac3c537](https://github.com/bartzandbartz-research/babregen/commit/ac3c53785a719e9def766dbc0e0ac7a3326d63eb))
* **commands:** say which babregen builds, takes in and verifies the pages of a session ([111fd1e](https://github.com/bartzandbartz-research/babregen/commit/111fd1ea3ebca217461eb8210dc6382296e00b91))
* **changelog:** list the fixes of the review pages in 0.2.0 ([436125d](https://github.com/bartzandbartz-research/babregen/commit/436125d1a6978299b264d15990b5056411d54ca3))
* refreeze the pages whose cells call a command or symbol that changed ([868ff16](https://github.com/bartzandbartz-research/babregen/commit/868ff16dfc662a5508d22be30dd399115b9aed69))
* **review:** say what the gate records about a proposal, in the maintainer's wording ([0fd9619](https://github.com/bartzandbartz-research/babregen/commit/0fd9619d9ba677e260b8d656dcccb375b3bfa995))
* **review:** describe the two coding stages, their files and the limit of the first page ([f98cae5](https://github.com/bartzandbartz-research/babregen/commit/f98cae57a48b406591e989985cf4b25378d8ffcf))
* **changelog:** list the two-page coding in 0.2.0 ([dceca82](https://github.com/bartzandbartz-research/babregen/commit/dceca827d67c32366a76341b2c9feee6007e82da))
* refreeze the pages whose cells call a command or symbol that changed ([227de04](https://github.com/bartzandbartz-research/babregen/commit/227de0482c6d50e4679299178e5a9b366eab2eb9))


### Features

* **BREAKING:** **mutate:** write the mutation file as format 1 with module, module hash, end line and diff - the file of `babregen mutate --out` now starts with a first line `format = 1` and holds `module` and `module_sha256` after `unit`, and each mutant holds `end_line` and `diff`; a reader that expects the old first key or the old key set breaks, and the keys that existed keep their meaning. The dataclasses `babregen.mutation.ScoreReport` (new fields `module` and `module_sha256`, placed after `unit`) and `babregen.mutation.Mutant` (new fields `end_line` and `diff`) gained required fields, so code that builds them by position or keyword without the new fields fails. The file is now part of the stability contract as `format = 1`. ([32310eb](https://github.com/bartzandbartz-research/babregen/commit/32310eb25e5682efa4a39a515fc099d0574a9c07))
* **review:** add the closed vocabularies and the strict, byte-stable file formats ([14a8ec4](https://github.com/bartzandbartz-research/babregen/commit/14a8ec461079b62d8ffef94aad2007de0779e6dc))
* **review:** read a run directory and ask git about commits ([a553e6a](https://github.com/bartzandbartz-research/babregen/commit/a553e6a1181dbf0259f5797c07c0001982b49d9d))
* **review:** add the page engine for the two human steps ([33a9f31](https://github.com/bartzandbartz-research/babregen/commit/33a9f31f071b5a78d5aa4d1dd2a5394649299bae))
* **review:** add added_in and commit_time to _git and an optional salt to proposal files ([c9bed87](https://github.com/bartzandbartz-research/babregen/commit/c9bed875812446da9ff77ec76c59c296f68bc50d))
* **gate:** add the command group babregen gate for the review of surviving mutants ([faff93a](https://github.com/bartzandbartz-research/babregen/commit/faff93a1ffb123d5fc1bc92c374ae264803f4955))
* **review:** add the coding steps start, check, page and intake ([5a74299](https://github.com/bartzandbartz-research/babregen/commit/5a74299a06f6eac96bf8a9ba9d1d0cb129ec4f27))
* **commands:** add babregen coding with start, check, page and intake ([0d5cbb9](https://github.com/bartzandbartz-research/babregen/commit/0d5cbb9f02ca9241492f1774e5675cc40418558e))
* **BREAKING:** **coding:** build the coding as two offline pages, one per stage, and drop the in-page reveal - `babregen coding page` writes `coding-own.html` (built from the run directories only, with no proposal in the file) and, after `answers-own.toml` is taken in and committed, `coding-final.html`; `coding intake` writes `answers-own.toml` and `answers-final.toml` and no longer `answers.toml`; the file kind `coding-answers` has a `stage` and a `previous_sha256` and no longer the keys `own_*`, `final_*` and `revisions` (they are now `category`, `confidence`, `gap_report`, `reason`, `note`, `started_at`, `saved_at`); in the review engine `page` returns a `Paged` and `intake` a `Taken`, the name `ANSWERS` is gone, and the vocabulary `STAGES` is now `GATE_STAGES` next to the new `CODING_STAGES`. ([7babcc4](https://github.com/bartzandbartz-research/babregen/commit/7babcc453aa521091b70e7f2cfe27bfd9c268900))
* **contract:** the commands `babregen coding` and `babregen gate` with their exit codes, the thirteen file kinds of the two human steps (each starts with `format = 1`) and the block of failing evaluations of `evaluations-<n>.txt` join the stability contract; the look of the pages does not.


## [0.1.0](https://github.com/bartzandbartz-research/babregen/compare/v0.0.1...v0.1.0) (2026-11-29)


### Bug Fixes

* **regen:** list the types that reports and measures read in depends_on ([22f335d](https://github.com/bartzandbartz-research/babregen/commit/22f335d8a4995de92fab072802c42314092ba042))
* **commands:** create the directory of -o FILE for schema and context ([b73ac02](https://github.com/bartzandbartz-research/babregen/commit/b73ac0238419de9cdeb8c041fbf9de63c56688a0))
* **local:** no absolute path in the canary prompt, and say when host is empty ([ceaaf83](https://github.com/bartzandbartz-research/babregen/commit/ceaaf83cf9ad6f114e08064520bab9106f6e92a9))
* **write:** list tests/test_regen_eval_<module>.py as an evaluation of the draft ([8d03783](https://github.com/bartzandbartz-research/babregen/commit/8d0378333657fc6fb95128120df8aa3593c6078d))
* **write:** no leading blank line and a summary that closes on its last text line ([3437e09](https://github.com/bartzandbartz-research/babregen/commit/3437e09baa2302a3568a6a1d3a54bda5a561ce5a))
* **write:** print wrote, next, then what is still open ([cc57d0b](https://github.com/bartzandbartz-research/babregen/commit/cc57d0b79af9661c4ebda3d0822e21689cec455d))
* **write:** say that the unit lists no evaluation file ([40aac5a](https://github.com/bartzandbartz-research/babregen/commit/40aac5ab20d82f1128978bc922d788791fc70176))
* **judge:** name a failing test once in the output of the evaluations ([a24c4da](https://github.com/bartzandbartz-research/babregen/commit/a24c4da07c9eb903bb44225d159449c4bd999522))
* **cli:** add the missing help texts of options and arguments ([cd11220](https://github.com/bartzandbartz-research/babregen/commit/cd1122083d55e8fafa29723e65759d94fb2c35a6))


### Code Refactoring

* **BREAKING:** **write:** write_unit returns a Written - write_unit(spec, module, pace) returns Written, not tuple[Path, list[Finding]]. ([6945ff9](https://github.com/bartzandbartz-research/babregen/commit/6945ff9527031e4bc2340e639ae974374982b719))


### Documentation

* remove the guide on running pi locally, which is not part of babregen ([bc3e15e](https://github.com/bartzandbartz-research/babregen/commit/bc3e15e3c4eefbe46b568030926896319f36bc5a))
* remove the cache files of the removed guide ([751fa9f](https://github.com/bartzandbartz-research/babregen/commit/751fa9f23bf615ef87476dec1dbe9931495d9e5e))
* **tutorials:** add "babregen step by step", its exercise sheet and the walkthrough ([97874f8](https://github.com/bartzandbartz-research/babregen/commit/97874f8de1dc6c7f20f6f6e1426b008cc9dcc300))
* freeze the output of the three step-by-step pages and of the landing page ([ed88b78](https://github.com/bartzandbartz-research/babregen/commit/ed88b78329f576e7e60a1800ab14d1df1cccc4f5))
* **plan:** add the plan of 0.1.0 with the decisions at gate 1 ([b41391d](https://github.com/bartzandbartz-research/babregen/commit/b41391d904a08a2f2dee0b0984934a05cb42dcfb))
* **plan:** keep the plan under docs/adr, where the check does not read it as a consumer ([c48f446](https://github.com/bartzandbartz-research/babregen/commit/c48f4469cac2ee7f7348724a7aebdc86edf4fa7b))
* **drivers:** say that only local refuses a dirty working tree ([145b25f](https://github.com/bartzandbartz-research/babregen/commit/145b25fac7d059736914e7aa7efba52186cbcca8))
* **commands:** say that a strict check and an archive in the tree do not go together ([22dadd0](https://github.com/bartzandbartz-research/babregen/commit/22dadd0d93c8b60dfa48ef9d92e0b276591f75db))
* **regen:** bring regen/README.md up to date ([f22593a](https://github.com/bartzandbartz-research/babregen/commit/f22593a07cc47a2735c1d8b062dcaf79d2fffc79))
* **api:** regenerate quartodoc reference stubs ([ad8833e](https://github.com/bartzandbartz-research/babregen/commit/ad8833e65dda2073c3aa700585f129aa3a6fb5cc))
* refreeze the pages whose output the fixes changed ([0f40aea](https://github.com/bartzandbartz-research/babregen/commit/0f40aea1e09ece7b7d1c35c5e9d2e5cc1851af80))
* **changelog:** refresh the Unreleased preview for 0.1.0 ([8787b1b](https://github.com/bartzandbartz-research/babregen/commit/8787b1be985372b53346227ee41bbe7812fddd4e))
* **regen:** revise the provenance of jsonout after the maintainer's comments ([4615b5a](https://github.com/bartzandbartz-research/babregen/commit/4615b5a454a065295b92509e324e4693ae882eaa))
* **regen:** record the maintainer's approval of the provenance of jsonout ([c6ee679](https://github.com/bartzandbartz-research/babregen/commit/c6ee67997552bd00fc5e350612c323b5e94cfe68))
* **regen:** align JSN-1 and JSN-2 with the provenance of jsonout ([114b11d](https://github.com/bartzandbartz-research/babregen/commit/114b11d865760fe433796c7a8803fe7b618c4f68))
* **regen:** rationale only in CTX-8 and MSR-1, free message text, order of names ([b7d9a22](https://github.com/bartzandbartz-research/babregen/commit/b7d9a2288437ee7187d7b23aea04c2ba4fbd48e1))
* **regen:** reports and measures import the types they read, for their annotations ([377ba87](https://github.com/bartzandbartz-research/babregen/commit/377ba8746a52f2ae3a3924509a43e634337e174f))
* refreeze every page whose cells call a command that changed ([94c55df](https://github.com/bartzandbartz-research/babregen/commit/94c55df451458d585ceb5331f8dab4b3e71ee267))
* **changelog:** refresh the Unreleased preview for 0.1.0 ([818cf80](https://github.com/bartzandbartz-research/babregen/commit/818cf80eee0fd995bb4e8d0de6e49a4775b59864))
* **regen:** add the protocol record of the study on 0.1.0 ([175c056](https://github.com/bartzandbartz-research/babregen/commit/175c0564e62eb68e77d67dce9d1fc9d16d1e8cc3))
* **regen:** record the maintainer's approval of the protocol of the study ([cc76080](https://github.com/bartzandbartz-research/babregen/commit/cc76080dc717e20ba66ee7973bd29df246718419))


### Features

* **BREAKING:** **context:** name the allowed imports as modules and names - the bytes of the context bundle change for every unit whose depends_on has a module.name entry; archived runs of those units report PROV08. The stability contract (docs/schema.qmd) names the new text. ([2fc0772](https://github.com/bartzandbartz-research/babregen/commit/2fc0772cb38046063b9bc5133ef60ae41765a7c8))


## [0.0.1](https://github.com/bartzandbartz-research/babregen/compare/v0.0.0...v0.0.1) (2026-11-28)


### Bug Fixes

* **BREAKING:** **spec:** one scanner, a detail on SpecError, blank values, and honest records ([1b56801](https://github.com/bartzandbartz-research/babregen/commit/1b56801bca9eaaad6488730c53dea60ce5916f7c))
* **write:** symbolic links, read-only records, long ids, byte-exact dry runs and stricter values ([9f606d1](https://github.com/bartzandbartz-research/babregen/commit/9f606d131d89681b9609f73704e58af9e71af615))
* **judge:** score and local work when the project is a subfolder of a git repository ([8a39ded](https://github.com/bartzandbartz-research/babregen/commit/8a39ded0a3d4c0de6955e58d293a7f90054bf332))


### Code Refactoring

* **spec:** one declarative table FIELDS replaces the key sets and type rules ([a8a2362](https://github.com/bartzandbartz-research/babregen/commit/a8a23625c41a28436cdbdb472c50e44b48862fde))
* **BREAKING:** read a run record as babregen writes it, nothing else ([f9ea803](https://github.com/bartzandbartz-research/babregen/commit/f9ea8037cc98900c3d7d763e96c1757e806dfeb8))
* **cli:** one structure for the commands, in a deliberate order ([5474149](https://github.com/bartzandbartz-research/babregen/commit/547414913a0b98304e3f5c7318c6e02345489fa9))


### Documentation

* add ADR 0001 and the plan for babregen 0.0.1 ([101252c](https://github.com/bartzandbartz-research/babregen/commit/101252c16f4d04d6eef8df07d58a431874573eb4))
* **schema:** show the JSON output exactly as the command prints it ([9465395](https://github.com/bartzandbartz-research/babregen/commit/94653955b64c0f890eeb428ac2f41c3af5fb85c4))
* **changelog:** regenerate the Unreleased preview and state what is new and breaking against spotregen 0.15.0 ([b3cda3b](https://github.com/bartzandbartz-research/babregen/commit/b3cda3b345f355ab249583d2bf057e899f0e45a2))
* **plan:** mark phases 2 to 4 done, and state the writers, explain and example in the changelog ([dda1509](https://github.com/bartzandbartz-research/babregen/commit/dda1509177508cb100aed9c81b8bd96fa7be62ec))
* **changelog:** refresh the Unreleased preview ([e7e67ba](https://github.com/bartzandbartz-research/babregen/commit/e7e67ba9e27a850d944133dfe98012391cd835fd))
* **regen:** declare the changelog and the plan as consumers of write ([8c7786a](https://github.com/bartzandbartz-research/babregen/commit/8c7786af86a83fed114307d38ddf97cf2e49aac3))
* name spotregen's ADR 0001 as the predecessor's, with its URL; mark breaking commits in the changelog template ([36b8e9d](https://github.com/bartzandbartz-research/babregen/commit/36b8e9d380547c78e267384d5cf1f56255653def))
* **changelog:** refresh the Unreleased preview, with breaking commits marked ([7188056](https://github.com/bartzandbartz-research/babregen/commit/7188056f602a1862c6b25e879a77c6db7305ca02))
* freeze the rendered reference pages of commands.order and commands.position ([9bc8225](https://github.com/bartzandbartz-research/babregen/commit/9bc8225139f48c7d7ef480d18e4cdc9617654e0e))
* **explain:** say what the keys of EXPLANATIONS and EXAMPLES are ([e3789b0](https://github.com/bartzandbartz-research/babregen/commit/e3789b04426918695bf65b7e5be694b3a23e3cda))
* **schema:** render the key tables from spec.FIELDS and state the decision id rule ([b1cc537](https://github.com/bartzandbartz-research/babregen/commit/b1cc53786822d14042a172e534a6d37bdfeb15f7))
* add 'Coming from spotregen' and the tutorial 'Write the records' ([8b816d6](https://github.com/bartzandbartz-research/babregen/commit/8b816d6e8deea306e76656bf456d16a377cc52a6))
* bring index, commands, editor and drivers pages in line with 0.0.1 ([d0ed228](https://github.com/bartzandbartz-research/babregen/commit/d0ed228950e0e82f998eeab015e16a8e05e20fcf))
* README and QUICKSTART for a newcomer; a test runs the first records ([286e20b](https://github.com/bartzandbartz-research/babregen/commit/286e20b931a8b65bfc0063c35ef2e286a83617d9))
* **adr:** accept ADR 0001 with the amendments found while building; mark phase 6 done ([10d7008](https://github.com/bartzandbartz-research/babregen/commit/10d70080c72cfc45f47a2f1d902f6a2d786f3b5a))
* **changelog:** refresh the Unreleased preview ([fa47e69](https://github.com/bartzandbartz-research/babregen/commit/fa47e69c7189665737859385f0274bb40d69caab))
* **spec:** say exactly what Field.empty exempts ([e95838d](https://github.com/bartzandbartz-research/babregen/commit/e95838d8bd300cd3e9d608297f476f41da2d6c2f))
* **schema:** state which run records PROV08 and PROV09 read and that others are ignored ([de6165e](https://github.com/bartzandbartz-research/babregen/commit/de6165e3eb15fe424092bdc05d9c17f67efe1543))
* **changelog:** refresh the Unreleased preview ([27d04fd](https://github.com/bartzandbartz-research/babregen/commit/27d04fd8f061117840220bbec6a74f0d54ac57d7))
* refresh the frozen Quarto outputs ([65b1c1d](https://github.com/bartzandbartz-research/babregen/commit/65b1c1dcd60080534c41e20acb2862cd5e94ee33))
* remove the working plan of 0.0.1, which is finished ([461c153](https://github.com/bartzandbartz-research/babregen/commit/461c1537697004e5d38d1c4b6dc61f0d00707382))


### Features

* **BREAKING:** import spotregen 0.15.0 as babregen, without the 0.13 migration and the 0.12 fallbacks ([6077eb6](https://github.com/bartzandbartz-research/babregen/commit/6077eb64a86973e34a17d2d03e96ab58ccd9fd86))
* **BREAKING:** **spec:** fold prose fields when they are loaded ([3ca2793](https://github.com/bartzandbartz-research/babregen/commit/3ca2793cbaeef5c3b953f00621e875c20da1cbd8))
* **scripts:** convert spotregen 0.15 records, convert babregen's own, drop the study records ([a6b1c1d](https://github.com/bartzandbartz-research/babregen/commit/a6b1c1df1ae3f4d0e6d4a13cedbe6c934cd6d55b))
* **schema:** JSON Schema of the three record kinds, derived from FIELDS ([3f636dc](https://github.com/bartzandbartz-research/babregen/commit/3f636dc68e50d8f7cf14b801dfdbf6f180945f5d))
* **BREAKING:** **checks:** suggest a similar name, and place a wrong name at its own line ([fbcac2f](https://github.com/bartzandbartz-research/babregen/commit/fbcac2f5792889faff2ab073e869af9ae4b22a7e))
* **cli:** babregen check --format json, and the JSON error document ([6f4f5e6](https://github.com/bartzandbartz-research/babregen/commit/6f4f5e647c3a85c4388ac7ba44946bb8ae945737))
* **explain:** babregen explain ID and babregen example KIND ([dbae374](https://github.com/bartzandbartz-research/babregen/commit/dbae374d28c1b60be43bcba5394b48e7b4bd0cf8))
* **BREAKING:** **write:** new-decision, add-intent and add-consumer; scaffold becomes write ([8aaa237](https://github.com/bartzandbartz-research/babregen/commit/8aaa237f9108f73c3417b0aa9d55cbef65494026))


## Before 0.0.1

babregen 0.0.1 starts from spotregen 0.15.0, the last release of its predecessor (tag
`v0.15.0` of `https://git-ce.rwth-aachen.de/thomas.bartz-beielstein/spotregen`). The history
of spotregen is not carried over; the history of babregen starts after the baseline tag
`v0.0.0`. New against spotregen 0.15.0: the schema as one table (`spec.FIELDS`) and
`babregen schema` with the editor files (`regen/schemas/`, `.taplo.toml`, `.vscode/`, the page
`docs/editor.qmd`); suggestions for a name that matches nothing; `check --format json`;
`explain ID` and `example KIND`, which need no `regen/` tree; the writers `new-decision`,
`add-intent` and `add-consumer` (and `new-unit`), which only create a file or append one block
and have `--dry-run`; the page `docs/commands.qmd`; the conversion script
`scripts/convert_spotregen_0_15.py`; one registration function per command.
Breaking against spotregen 0.15.0:

* the name: the package, the command, the environment variables and the key
  `babregen_version` of `run.toml`;
* prose fields are folded when they are loaded, a blank line in one is an error, and so is a
  line break in a name (spotregen kept the line breaks and needed a backslash at every line
  end); records are converted once with `scripts/convert_spotregen_0_15.py`;
* a blank required text, an empty prose entry and an empty `[pace]` policy are errors;
* a run record is read as babregen writes it (`status`, `started` as
  `YYYY-MM-DDTHH:MM:SSZ`), and the migration of 0.12 records is gone;
* `EVAL03` and `PROV01` report the line of the wrong name, `Finding` has a sixth field
  `suggestion`, and `SpecError` has the attributes `detail` and `suggestion`;
* the archived runs of spotregen are not carried over;
* the module `babregen.scaffold` is `babregen.write` (`scaffold_unit` and `write_unit` keep their
  names and are importable from `babregen`), and the drafts of `new-unit` carry two more comment
  lines; the writers have a stability clause: they only create or append.
