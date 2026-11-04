from app.config import MAX_LONGUEUR_QUESTION

def controle_question(question):
    question=question.strip()
    if not question :
        raise ValueError("posez votre question")

    if len(question) > MAX_LONGUEUR_QUESTION :
        raise ValueError("la question est trop longue")

    return question

if __name__=="__main__":
    questions=["","  ","00  ","   Quel est le total ?  "]
    for question in questions:
        try:
            print(controle_question(question))
        except ValueError as e:
            print(e)