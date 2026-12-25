"""Single worker for the demonstration container."""
import os
import uvicorn


def port():
    value = os.getenv("PORT","8000")
    if not value.isascii() or not value.isdecimal() or len(value)>5 or not 1<=int(value)<=65535:
        raise ValueError("Invalid PORT")
    return int(value)


if __name__=="__main__":
    uvicorn.run("app.main:app",host="0.0.0.0",port=port(),workers=1,
                proxy_headers=False,access_log=False,timeout_keep_alive=5)
