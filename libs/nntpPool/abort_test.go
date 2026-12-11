package nntpPool

import (
	"bufio"
	"context"
	"fmt"
	"net"
	"strings"
	"testing"
	"time"

	"github.com/Tensai75/nntp"
)

func TestCloseDuringOverviewAbortsTransport(t *testing.T) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()

	reading := make(chan struct{})
	serverDone := make(chan struct{})
	go func() {
		defer close(serverDone)
		server, err := listener.Accept()
		if err != nil {
			return
		}
		defer server.Close()
		if _, err = fmt.Fprint(server, "200 ready\r\n"); err != nil {
			return
		}
		line, err := bufio.NewReader(server).ReadString('\n')
		if err != nil || !strings.HasPrefix(line, "OVER ") {
			return
		}
		if _, err = fmt.Fprint(server, "224 follows\r\n"); err != nil {
			return
		}
		close(reading)
		_, _ = server.Read(make([]byte, 1))
	}()

	conn, err := nntp.Dial("tcp", listener.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	wrapper := &NNTPConn{Conn: conn}
	finished := make(chan error, 1)
	go func() {
		_, err := conn.Overview(1, 2)
		finished <- err
	}()
	<-reading
	wrapper.Close()
	select {
	case err := <-finished:
		if err == nil {
			t.Fatal("Overview unexpectedly succeeded after Close")
		}
	case <-time.After(time.Second):
		t.Fatal("Close did not unblock Overview")
	}
	select {
	case <-serverDone:
	case <-time.After(time.Second):
		t.Fatal("server was not released after Close")
	}
}

func TestCanceledGetDoesNotClosePool(t *testing.T) {
	pool := &connectionPool{connsChan: make(chan NNTPConn), created: true}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	_, err := pool.Get(ctx)
	if err != context.Canceled {
		t.Fatalf("Get error = %v, want context.Canceled", err)
	}
	if pool.closed {
		t.Fatal("Get closed the shared pool when only its caller was canceled")
	}
}

func TestCanceledGetWhileWaitingDoesNotClosePool(t *testing.T) {
	pool := &connectionPool{connsChan: make(chan NNTPConn), created: true}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	result := make(chan error, 1)
	go func() {
		_, err := pool.Get(ctx)
		result <- err
	}()
	time.Sleep(10 * time.Millisecond)
	cancel()
	select {
	case err := <-result:
		if err != context.Canceled {
			t.Fatalf("Get error = %v, want context.Canceled", err)
		}
	case <-time.After(time.Second):
		t.Fatal("Get ignored cancellation while waiting for a connection")
	}
	if pool.closed {
		t.Fatal("Get closed the shared pool when only its caller was canceled")
	}
}

func TestNNTPConnCloseIsConcurrentSafe(t *testing.T) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	serverDone := make(chan struct{})
	go func() {
		defer close(serverDone)
		server, err := listener.Accept()
		if err != nil {
			return
		}
		defer server.Close()
		_, _ = fmt.Fprint(server, "200 ready\r\n")
		_, _ = server.Read(make([]byte, 1))
	}()
	conn, err := nntp.Dial("tcp", listener.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	wrapper := &NNTPConn{Conn: conn}
	done := make(chan struct{}, 16)
	for i := 0; i < 16; i++ {
		go func() {
			wrapper.Close()
			done <- struct{}{}
		}()
	}
	for i := 0; i < 16; i++ {
		select {
		case <-done:
		case <-time.After(time.Second):
			t.Fatal("concurrent Close blocked")
		}
	}
	select {
	case <-serverDone:
	case <-time.After(time.Second):
		t.Fatal("concurrent Close did not close transport")
	}
}
